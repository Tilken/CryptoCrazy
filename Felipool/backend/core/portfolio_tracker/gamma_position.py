"""Gamma Hypervisor position detector (active LP cbBTC/USDC Base).

Hypervisor é ERC-20 cujas shares correspondem a posição LP V3 ativa.
On-chain reads:
- shares = balanceOf(wallet)
- totalSupply()
- getTotalAmounts() → (amount0, amount1) underlying tokens
- amount_user_i = shares / totalSupply * amount_total_i

APY current: via DeFiLlama yields (project=gamma) ou Gamma subgraph;
fallback 8% (mediana histórica cbBTC/USDC vault).
"""
from __future__ import annotations

import logging
from typing import Optional

import aiohttp

from core.portfolio_tracker.base import (
    PositionState, PositionStatus, ProtocolKind, CHAIN_NAME_BY_ID,
    eth_call, encode_call_balanceOf, encode_call_simple,
    decode_uint256, decode_uint256_pair, compute_status, now_iso,
)
from core.portfolio_tracker.positions_config import PositionConfig

logger = logging.getLogger(__name__)

GAMMA_APY_FALLBACK = 0.08


async def _fetch_token_price_usd(chain_id: int, address: str) -> float:
    """Lookup via DeFiLlama coins endpoint."""
    chain_key = {1: "ethereum", 8453: "base", 42161: "arbitrum", 10: "optimism"}.get(chain_id, "ethereum")
    url = f"https://coins.llama.fi/prices/current/{chain_key}:{address.lower()}"
    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as s:
            async with s.get(url) as r:
                if r.status != 200:
                    return 0.0
                body = await r.json()
                for v in body.get("coins", {}).values():
                    return float(v.get("price", 0))
    except Exception as e:
        logger.debug(f"defillama price fetch falhou: {e}")
    return 0.0


async def _fetch_gamma_apy_defillama(hypervisor_addr: str) -> float:
    """Procura este hypervisor na lista yields DeFiLlama (project=gamma)."""
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as s:
            async with s.get("https://yields.llama.fi/pools") as r:
                if r.status != 200:
                    return GAMMA_APY_FALLBACK
                body = await r.json()
        for p in body.get("data", []):
            if p.get("project") != "gamma":
                continue
            pool_id = (p.get("pool") or "").lower()
            # Algumas integrações usam {address}_{chain}; comparamos substring
            if hypervisor_addr.lower() in pool_id or pool_id in hypervisor_addr.lower():
                apy = (p.get("apy") or p.get("apyBase") or 0) / 100.0
                return float(apy) if apy > 0 else GAMMA_APY_FALLBACK
        return GAMMA_APY_FALLBACK
    except Exception as e:
        logger.debug(f"gamma APY fetch falhou: {e}")
    return GAMMA_APY_FALLBACK


async def detect_gamma_position(
    cfg: PositionConfig,
    wallet: str,
    price_fn=None,
    apy_fn=None,
    token0_addr: Optional[str] = None,
    token1_addr: Optional[str] = None,
    token0_decimals: int = 8,    # cbBTC = 8
    token1_decimals: int = 6,    # USDC = 6
) -> PositionState:
    """Lê posição num Gamma Hypervisor.

    Por enquanto token addresses passados explicitamente (mais robusto que
    decodar bytecode). Em produção, ler via `token0()` / `token1()` do hypervisor.
    """
    if price_fn is None:
        price_fn = _fetch_token_price_usd
    if apy_fn is None:
        apy_fn = _fetch_gamma_apy_defillama

    try:
        shares = decode_uint256(await eth_call(cfg.chain_id, cfg.contract_address, encode_call_balanceOf(wallet)))
        if shares == 0:
            return _empty(cfg, "zero balance")
        total_supply = decode_uint256(await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("totalSupply()")))
        if total_supply == 0:
            return _empty(cfg, "total supply zero")
        amt0_raw, amt1_raw = decode_uint256_pair(
            await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("getTotalAmounts()"))
        )
    except Exception as e:
        logger.warning(f"gamma on-chain read falhou: {e}")
        return _empty(cfg, f"rpc_err:{type(e).__name__}")

    share_ratio = shares / total_supply
    user_amt0 = (amt0_raw * shares) / total_supply / (10 ** token0_decimals)
    user_amt1 = (amt1_raw * shares) / total_supply / (10 ** token1_decimals)

    price0 = (await price_fn(cfg.chain_id, token0_addr)) if token0_addr else 0.0
    price1 = (await price_fn(cfg.chain_id, token1_addr)) if token1_addr else 1.0  # USDC = $1

    current_value_usd = user_amt0 * price0 + user_amt1 * price1
    apy = await apy_fn(cfg.contract_address)

    pnl_usd = current_value_usd - cfg.principal_usd
    pnl_pct = (pnl_usd / cfg.principal_usd * 100) if cfg.principal_usd > 0 else 0.0
    status = compute_status(pnl_pct=pnl_pct, current_value_usd=current_value_usd)

    return PositionState(
        position_id=cfg.position_id,
        protocol=ProtocolKind.GAMMA_HYPERVISOR.value,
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
        raw_data={
            "shares": shares, "total_supply": total_supply, "share_ratio": share_ratio,
            "user_amt0": user_amt0, "user_amt1": user_amt1,
            "price0": price0, "price1": price1,
        },
    )


def _empty(cfg: PositionConfig, reason: str) -> PositionState:
    return PositionState(
        position_id=cfg.position_id,
        protocol=ProtocolKind.GAMMA_HYPERVISOR.value,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id, asset_symbol=cfg.asset_symbol,
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=0.0,
        unrealized_pnl_usd=-cfg.principal_usd,
        unrealized_pnl_pct=-100.0 if cfg.principal_usd > 0 else 0.0,
        apy_current=GAMMA_APY_FALLBACK,
        status=PositionStatus.UNKNOWN.value,
        last_updated=now_iso(),
        label=cfg.label,
        raw_data={"reason": reason},
    )
