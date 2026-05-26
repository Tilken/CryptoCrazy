"""Ondo USDY position detector.

USDY é ERC-20 com apreciação de preço (não rebase). Preço atual via
DeFiLlama coins API ou Ondo direct contract `getPricePerShare`-ish.

Fallback simples: assume APY = 5.0 % (snapshot da treasury bill backing
em mai/2026). Balance USDY × price = current_value_usd.
"""
from __future__ import annotations

import logging

import aiohttp

from core.portfolio_tracker.base import (
    PositionState, PositionStatus, ProtocolKind, CHAIN_NAME_BY_ID,
    eth_call, encode_call_balanceOf, encode_call_simple,
    decode_uint256, compute_status, now_iso,
)
from core.portfolio_tracker.positions_config import PositionConfig

logger = logging.getLogger(__name__)

# Ondo official APY snapshot (mai/2026). Atualizar via cron Ondo dashboard.
USDY_APR_SNAPSHOT = 0.050


async def _fetch_usdy_price_defillama() -> float:
    """USDY preço via DeFiLlama coins endpoint. Retorna USD por USDY."""
    url = "https://coins.llama.fi/prices/current/ethereum:0x96f6ef951840721adbf46ac996b59e0235cb985c"
    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as s:
            async with s.get(url) as r:
                if r.status != 200:
                    return 1.0
                body = await r.json()
                coins = body.get("coins", {})
                # API returns price keyed by chain:address; pegamos o primeiro
                for v in coins.values():
                    return float(v.get("price", 1.0))
    except Exception as e:
        logger.debug(f"USDY price fetch falhou: {e}")
    return 1.0


async def detect_ondo_usdy_position(
    cfg: PositionConfig,
    wallet: str,
    price_fn=None,
) -> PositionState:
    if price_fn is None:
        price_fn = _fetch_usdy_price_defillama
    try:
        bal_hex = await eth_call(cfg.chain_id, cfg.contract_address, encode_call_balanceOf(wallet))
        balance_raw = decode_uint256(bal_hex)
        if balance_raw == 0:
            return _empty(cfg, "zero balance")

        # USDY has 18 decimals
        dec_hex = await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("decimals()"))
        decimals = decode_uint256(dec_hex) or 18
        balance_tokens = balance_raw / (10 ** decimals)
    except Exception as e:
        logger.warning(f"USDY on-chain read falhou: {e}")
        return _empty(cfg, f"rpc_err:{type(e).__name__}")

    price_usd = await price_fn()
    current_value_usd = balance_tokens * price_usd
    pnl_usd = current_value_usd - cfg.principal_usd
    pnl_pct = (pnl_usd / cfg.principal_usd * 100) if cfg.principal_usd > 0 else 0.0
    status = compute_status(pnl_pct=pnl_pct, current_value_usd=current_value_usd)

    return PositionState(
        position_id=cfg.position_id,
        protocol=ProtocolKind.ONDO_USDY.value,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id,
        asset_symbol="USDY",
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=round(current_value_usd, 4),
        unrealized_pnl_usd=round(pnl_usd, 4),
        unrealized_pnl_pct=round(pnl_pct, 4),
        apy_current=USDY_APR_SNAPSHOT,
        status=status,
        last_updated=now_iso(),
        label=cfg.label,
        raw_data={"balance_tokens": balance_tokens, "price_usd": price_usd},
    )


def _empty(cfg: PositionConfig, reason: str) -> PositionState:
    return PositionState(
        position_id=cfg.position_id,
        protocol=ProtocolKind.ONDO_USDY.value,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id, asset_symbol="USDY",
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=0.0,
        unrealized_pnl_usd=-cfg.principal_usd,
        unrealized_pnl_pct=-100.0 if cfg.principal_usd > 0 else 0.0,
        apy_current=USDY_APR_SNAPSHOT,
        status=PositionStatus.UNKNOWN.value,
        last_updated=now_iso(),
        label=cfg.label,
        raw_data={"reason": reason},
    )
