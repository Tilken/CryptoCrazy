"""Ondo USDY position detector.

USDY é ERC-20 com apreciação de preço (não rebase). Preço atual via
DeFiLlama coins API. Falha de preço → estado untracked (USDY ≈ $1.09,
inventar $1.00 criaria um "drop" falso de ~8%).

APY fallback: 5.0% (T-bill backing, snapshot mai/2026), marcado como
apy_source=fallback quando usado.
"""
from __future__ import annotations

import logging
from typing import Optional

from core.portfolio_tracker.base import (
    PositionState, ProtocolKind, CHAIN_NAME_BY_ID,
    eth_call, encode_call_balanceOf, encode_call_simple,
    decode_uint256, compute_status, now_iso, make_empty_state,
    fetch_price_defillama, fetch_yields_pools,
)
from core.portfolio_tracker.positions_config import PositionConfig

logger = logging.getLogger(__name__)

# Ondo official APY snapshot (mai/2026) — só usado com apy_source=fallback.
USDY_APR_SNAPSHOT = 0.050

# USDY canonical no Ethereum (DeFiLlama tem preço confiável lá)
USDY_ETHEREUM = "0x96f6ef951840721adbf46ac996b59e0235cb985c"


async def _fetch_usdy_price_defillama() -> Optional[float]:
    """USDY preço via DeFiLlama coins. None em falha (nunca inventa $1)."""
    return await fetch_price_defillama(1, USDY_ETHEREUM)


async def _fetch_usdy_apy() -> Optional[float]:
    """APY live via DeFiLlama yields (project=ondo / symbol USDY)."""
    pools = await fetch_yields_pools()
    if not pools:
        return None
    for p in pools:
        proj = (p.get("project") or "").lower()
        sym = (p.get("symbol") or "").upper()
        if "ondo" in proj and "USDY" in sym:
            apy = (p.get("apy") or p.get("apyBase") or 0) / 100.0
            return float(apy) if apy > 0 else None
    return None


async def detect_ondo_usdy_position(
    cfg: PositionConfig,
    wallet: str,
    price_fn=None,
    apy_fn=None,
) -> PositionState:
    proto = ProtocolKind.ONDO_USDY.value
    if price_fn is None:
        price_fn = _fetch_usdy_price_defillama
    if apy_fn is None:
        apy_fn = _fetch_usdy_apy
    try:
        bal_hex = await eth_call(cfg.chain_id, cfg.contract_address, encode_call_balanceOf(wallet))
        balance_raw = decode_uint256(bal_hex)
        if balance_raw == 0:
            return make_empty_state(cfg, proto, "zero balance (posição não encontrada na wallet)",
                                    apy=USDY_APR_SNAPSHOT)

        # USDY has 18 decimals
        dec_hex = await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("decimals()"))
        decimals = decode_uint256(dec_hex) or 18
        balance_tokens = balance_raw / (10 ** decimals)
    except Exception as e:
        logger.warning(f"USDY on-chain read falhou: {e}")
        return make_empty_state(cfg, proto, f"rpc_err:{type(e).__name__}", apy=USDY_APR_SNAPSHOT)

    price_usd = await price_fn()
    if price_usd is None or price_usd <= 0:
        return make_empty_state(cfg, proto, "price unavailable (DeFiLlama)", apy=USDY_APR_SNAPSHOT)

    apy_live = await apy_fn()
    if apy_live is not None and apy_live > 0:
        apy, apy_source = float(apy_live), "live"
    else:
        apy, apy_source = USDY_APR_SNAPSHOT, "fallback"

    current_value_usd = balance_tokens * price_usd
    pnl_usd = current_value_usd - cfg.principal_usd
    pnl_pct = (pnl_usd / cfg.principal_usd * 100) if cfg.principal_usd > 0 else 0.0
    status = compute_status(pnl_pct=pnl_pct, current_value_usd=current_value_usd)

    return PositionState(
        position_id=cfg.position_id,
        protocol=proto,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id,
        asset_symbol="USDY",
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=round(current_value_usd, 4),
        unrealized_pnl_usd=round(pnl_usd, 4),
        unrealized_pnl_pct=round(pnl_pct, 4),
        apy_current=apy,
        status=status,
        last_updated=now_iso(),
        label=cfg.label,
        raw_data={"balance_tokens": balance_tokens, "price_usd": price_usd,
                  "apy_source": apy_source},
    )
