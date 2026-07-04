"""Revert Lend USDC position detector — ERC-4626 vault (rlUSDC)."""
from __future__ import annotations

import logging
from typing import Optional

from core.portfolio_tracker.base import (
    PositionState, ProtocolKind, CHAIN_NAME_BY_ID,
    eth_call, encode_call_balanceOf, encode_call_convertToAssets,
    decode_uint256, compute_status, now_iso, make_empty_state,
    fetch_yields_pools,
)
from core.portfolio_tracker.positions_config import PositionConfig

logger = logging.getLogger(__name__)

REVERT_APY_FALLBACK = 0.07  # snapshot mai/2026 — usado com apy_source=fallback


async def _fetch_revert_apy_defillama(vault_addr: str) -> Optional[float]:
    """Procura este vault na yields DeFiLlama (project=revert*). None se não achar."""
    pools = await fetch_yields_pools()
    if not pools:
        return None
    for p in pools:
        proj = p.get("project") or ""
        if "revert" not in proj.lower():
            continue
        pool_id = (p.get("pool") or "").lower()
        if vault_addr.lower() in pool_id or pool_id in vault_addr.lower():
            apy = (p.get("apy") or p.get("apyBase") or 0) / 100.0
            return float(apy) if apy > 0 else None
    return None


async def detect_revert_lend_position(
    cfg: PositionConfig, wallet: str, apy_fn=None,
) -> PositionState:
    proto = ProtocolKind.REVERT_LEND.value
    if apy_fn is None:
        apy_fn = _fetch_revert_apy_defillama

    try:
        shares = decode_uint256(await eth_call(cfg.chain_id, cfg.contract_address, encode_call_balanceOf(wallet)))
        if shares == 0:
            return make_empty_state(cfg, proto, "zero balance (posição não encontrada na wallet)",
                                    apy=REVERT_APY_FALLBACK)
        assets_raw = decode_uint256(await eth_call(
            cfg.chain_id, cfg.contract_address, encode_call_convertToAssets(shares),
        ))
        # underlying USDC has 6 decimals
        decimals = 6 if cfg.asset_symbol.upper() == "USDC" else 18
        current_value_usd = assets_raw / (10 ** decimals)
    except Exception as e:
        logger.warning(f"Revert on-chain read falhou: {e}")
        return make_empty_state(cfg, proto, f"rpc_err:{type(e).__name__}", apy=REVERT_APY_FALLBACK)

    apy_live = await apy_fn(cfg.contract_address)
    if apy_live is not None and apy_live > 0:
        apy, apy_source = float(apy_live), "live"
    else:
        apy, apy_source = REVERT_APY_FALLBACK, "fallback"

    pnl_usd = current_value_usd - cfg.principal_usd
    pnl_pct = (pnl_usd / cfg.principal_usd * 100) if cfg.principal_usd > 0 else 0.0
    status = compute_status(pnl_pct=pnl_pct, current_value_usd=current_value_usd)

    return PositionState(
        position_id=cfg.position_id, protocol=proto,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id, asset_symbol=cfg.asset_symbol,
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=round(current_value_usd, 4),
        unrealized_pnl_usd=round(pnl_usd, 4),
        unrealized_pnl_pct=round(pnl_pct, 4),
        apy_current=apy, status=status, last_updated=now_iso(),
        label=cfg.label,
        raw_data={"shares": shares, "assets_raw": assets_raw, "apy_source": apy_source},
    )
