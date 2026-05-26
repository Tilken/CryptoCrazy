"""Hyperliquid HLP vault position detector — via L1 API (não EVM)."""
from __future__ import annotations

import logging
from typing import Optional

import aiohttp

from core.portfolio_tracker.base import (
    PositionState, PositionStatus, ProtocolKind, CHAIN_NAME_BY_ID,
    compute_status, now_iso,
)
from core.portfolio_tracker.positions_config import PositionConfig

logger = logging.getLogger(__name__)

HL_API = "https://api.hyperliquid.xyz/info"
HLP_VAULT = "0xdfc24b077bc1425ad1dea75bcb6f8158e10df303"


async def _fetch_user_vault_equities(wallet: str) -> list[dict]:
    """POST /info {type:userVaultEquities,user:wallet}."""
    payload = {"type": "userVaultEquities", "user": wallet}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
            async with s.post(HL_API, json=payload) as r:
                if r.status != 200:
                    return []
                return await r.json()
    except Exception as e:
        logger.warning(f"HL userVaultEquities falhou: {e}")
        return []


async def _fetch_vault_apr(vault_addr: str) -> float:
    """Vault APR a partir de vaultDetails.followerState ou portfolio['allTime'].

    Fallback: 12 % (HLP histórico mai/2026).
    """
    payload = {"type": "vaultDetails", "vaultAddress": vault_addr}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
            async with s.post(HL_API, json=payload) as r:
                if r.status != 200:
                    return 0.12
                body = await r.json()
        # APR campo varia; tenta apr/aprAnnualized; sem ser canonico cair pro default
        apr = body.get("apr") or body.get("aprAnnualized") or 0
        if apr:
            return float(apr) if apr < 1 else float(apr) / 100.0
    except Exception as e:
        logger.debug(f"HL vaultDetails falhou: {e}")
    return 0.12


async def detect_hyperliquid_hlp_position(
    cfg: PositionConfig, wallet: str,
    equities_fn=None, apr_fn=None,
) -> PositionState:
    if equities_fn is None:
        equities_fn = _fetch_user_vault_equities
    if apr_fn is None:
        apr_fn = _fetch_vault_apr

    equities = await equities_fn(wallet)
    target_vault = (cfg.contract_address or HLP_VAULT).lower()
    found = None
    for e in equities:
        va = (e.get("vaultAddress") or "").lower()
        if va == target_vault:
            found = e
            break

    if found is None:
        return _empty(cfg, "vault não encontrado pra este wallet")

    try:
        current_value_usd = float(found.get("equity") or 0)
    except (TypeError, ValueError):
        current_value_usd = 0.0

    apy = await apr_fn(target_vault)
    pnl_usd = current_value_usd - cfg.principal_usd
    pnl_pct = (pnl_usd / cfg.principal_usd * 100) if cfg.principal_usd > 0 else 0.0
    status = compute_status(pnl_pct=pnl_pct, current_value_usd=current_value_usd)
    locked_ts = found.get("lockedUntilTimestamp")

    return PositionState(
        position_id=cfg.position_id, protocol=ProtocolKind.HYPERLIQUID_VAULT.value,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, "Hyperliquid"),
        chain_id=cfg.chain_id, asset_symbol=cfg.asset_symbol,
        contract_address=target_vault,
        principal_usd=cfg.principal_usd,
        current_value_usd=round(current_value_usd, 4),
        unrealized_pnl_usd=round(pnl_usd, 4),
        unrealized_pnl_pct=round(pnl_pct, 4),
        apy_current=apy, status=status, last_updated=now_iso(),
        label=cfg.label,
        raw_data={"locked_until_ts": locked_ts, "raw_equity": found.get("equity")},
    )


def _empty(cfg: PositionConfig, reason: str) -> PositionState:
    return PositionState(
        position_id=cfg.position_id, protocol=ProtocolKind.HYPERLIQUID_VAULT.value,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, "Hyperliquid"),
        chain_id=cfg.chain_id, asset_symbol=cfg.asset_symbol,
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=0.0,
        unrealized_pnl_usd=-cfg.principal_usd,
        unrealized_pnl_pct=-100.0 if cfg.principal_usd > 0 else 0.0,
        apy_current=0.12, status=PositionStatus.UNKNOWN.value,
        last_updated=now_iso(), label=cfg.label,
        raw_data={"reason": reason},
    )
