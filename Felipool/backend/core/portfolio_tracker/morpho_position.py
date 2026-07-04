"""Morpho MetaMorpho vault position detector (ERC-4626).

On-chain reads:
- shares = balanceOf(wallet)
- assets = convertToAssets(shares)   → underlying USDC raw (com decimals)
- decimals (cache)

APY current: melhor é via Morpho GraphQL API (vault.state.netApy). Caímos
para 0.0 em fallback.
"""
from __future__ import annotations

import logging
from typing import Optional

from core.portfolio_tracker.base import (
    PositionState, ProtocolKind,
    CHAIN_NAME_BY_ID,
    eth_call, encode_call_balanceOf, encode_call_convertToAssets, encode_call_simple,
    decode_uint256, compute_status, now_iso, make_empty_state,
    fetch_yields_pools,
)
from core.portfolio_tracker.positions_config import PositionConfig

logger = logging.getLogger(__name__)

MORPHO_APY_FALLBACK = 0.05  # último recurso; marcado como apy_source=fallback


async def _read_decimals(chain_id: int, contract: str) -> int:
    try:
        r = await eth_call(chain_id, contract, encode_call_simple("decimals()"))
        return decode_uint256(r) or 18
    except Exception:
        return 18


async def _fetch_vault_apy_morpho_api(
    vault_addr: str, chain_id: int,
    api_fn=None,
) -> Optional[float]:
    """APY do vault. Preferência: core.morpho_scanner (quando a branch tiver);
    fallback: DeFiLlama yields project=morpho*. None se nada encontrar."""
    if api_fn is None:
        try:
            from core.morpho_scanner import list_top_supply_markets
            api_fn = list_top_supply_markets
        except ImportError:
            api_fn = None
    if api_fn is not None:
        try:
            out = await api_fn(chain_ids=[chain_id], trusted_only=False, top_n=100)
            for v in out.get("vaults", []):
                if v.address.lower() == vault_addr.lower():
                    apy = float(v.net_apy)
                    return apy if apy > 0 else None
        except Exception as e:
            logger.debug(f"morpho APY fetch failed: {e}")
            return None
    # Fallback DeFiLlama: pool id costuma conter o address do vault
    pools = await fetch_yields_pools()
    if not pools:
        return None
    for p in pools:
        if "morpho" not in (p.get("project") or "").lower():
            continue
        if vault_addr.lower() in (p.get("pool") or "").lower():
            apy = (p.get("apy") or p.get("apyBase") or 0) / 100.0
            return float(apy) if apy > 0 else None
    return None


async def detect_morpho_vault_position(
    cfg: PositionConfig,
    wallet: str,
    api_fn=None,
) -> PositionState:
    """Lê shares + valor on-chain + APY via Morpho API."""
    try:
        shares_hex, decimals = await _read_morpho_state(cfg.chain_id, cfg.contract_address, wallet)
        shares = decode_uint256(shares_hex)
        if shares == 0:
            return make_empty_state(cfg, ProtocolKind.MORPHO_VAULT.value,
                                    "zero balance (posição não encontrada na wallet)",
                                    apy=MORPHO_APY_FALLBACK)

        assets_hex = await eth_call(
            cfg.chain_id, cfg.contract_address,
            encode_call_convertToAssets(shares),
        )
        assets_raw = decode_uint256(assets_hex)
        # vault asset (USDC) has its own decimals — assume 6 for USDC,
        # but the asset() call would be more correct. Best-effort heurística:
        asset_decimals = 6 if cfg.asset_symbol.upper() in ("USDC", "USDT") else decimals
        current_value_usd = assets_raw / (10 ** asset_decimals)
    except Exception as e:
        logger.warning(f"morpho on-chain read falhou: {e}")
        return make_empty_state(cfg, ProtocolKind.MORPHO_VAULT.value,
                                f"rpc_err:{type(e).__name__}", apy=MORPHO_APY_FALLBACK)

    apy_live = await _fetch_vault_apy_morpho_api(cfg.contract_address, cfg.chain_id, api_fn=api_fn)
    if apy_live is not None and apy_live > 0:
        apy, apy_source = float(apy_live), "live"
    else:
        apy, apy_source = MORPHO_APY_FALLBACK, "fallback"

    pnl_usd = current_value_usd - cfg.principal_usd
    pnl_pct = (pnl_usd / cfg.principal_usd * 100) if cfg.principal_usd > 0 else 0.0
    status = compute_status(pnl_pct=pnl_pct, current_value_usd=current_value_usd)

    return PositionState(
        position_id=cfg.position_id,
        protocol=ProtocolKind.MORPHO_VAULT.value,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id,
        asset_symbol=cfg.asset_symbol,
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=round(current_value_usd, 4),
        unrealized_pnl_usd=round(pnl_usd, 4),
        unrealized_pnl_pct=round(pnl_pct, 4),
        apy_current=apy,
        status=status,
        last_updated=now_iso(),
        label=cfg.label,
        raw_data={"shares": shares, "decimals": decimals, "assets_raw": assets_raw,
                  "apy_source": apy_source},
    )


async def _read_morpho_state(chain_id: int, contract: str, wallet: str):
    shares_hex = await eth_call(chain_id, contract, encode_call_balanceOf(wallet))
    decimals = await _read_decimals(chain_id, contract)
    return shares_hex, decimals
