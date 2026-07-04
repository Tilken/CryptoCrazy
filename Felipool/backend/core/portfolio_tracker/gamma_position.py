"""Gamma Hypervisor position detector (active LP cbBTC/USDC Base).

Hypervisor é ERC-20 cujas shares correspondem a posição LP V3 ativa.
On-chain reads:
- shares = balanceOf(wallet); totalSupply()
- getTotalAmounts() → (amount0, amount1) underlying tokens
- token0()/token1() + decimals() de cada — lidos on-chain (não assumidos)
- baseLower()/baseUpper()/currentTick() → range da posição base (best-effort,
  alimenta o alerta out-of-range e a calculadora de IL/hedge)

Preços via DeFiLlama; falha de preço → estado untracked (nunca inventa $1/$0).
APY via DeFiLlama yields (cache 10 min); fallback 8% marcado como "fallback".
"""
from __future__ import annotations

import logging
from typing import Optional

from core.portfolio_tracker.base import (
    PositionState, ProtocolKind, CHAIN_NAME_BY_ID, ZERO_ADDRESS,
    eth_call, encode_call_balanceOf, encode_call_simple,
    decode_uint256, decode_uint256_pair, decode_int256, decode_address,
    compute_status, now_iso, make_empty_state,
    fetch_price_defillama, fetch_yields_pools,
)
from core.portfolio_tracker.positions_config import PositionConfig

logger = logging.getLogger(__name__)

GAMMA_APY_FALLBACK = 0.08


async def _fetch_gamma_apy_defillama(hypervisor_addr: str) -> Optional[float]:
    """Procura este hypervisor na lista yields DeFiLlama (project=gamma).

    Retorna None se não encontrado / fetch falhou (caller aplica fallback).
    """
    pools = await fetch_yields_pools()
    if not pools:
        return None
    for p in pools:
        if p.get("project") != "gamma":
            continue
        pool_id = (p.get("pool") or "").lower()
        # Algumas integrações usam {address}_{chain}; comparamos substring
        if hypervisor_addr.lower() in pool_id or pool_id in hypervisor_addr.lower():
            apy = (p.get("apy") or p.get("apyBase") or 0) / 100.0
            return float(apy) if apy > 0 else None
    return None


def tick_to_human_price(tick: int, dec0: int, dec1: int) -> float:
    """Preço humano (token1 por token0) a partir de tick Uniswap V3."""
    return (1.0001 ** tick) * (10 ** (dec0 - dec1))


async def _read_range_data(chain_id: int, hypervisor: str, dec0: int, dec1: int) -> dict:
    """Range da posição base + tick atual (best-effort — falha não mata a valoração)."""
    out: dict = {}
    try:
        base_lower = decode_int256(await eth_call(chain_id, hypervisor, encode_call_simple("baseLower()")))
        base_upper = decode_int256(await eth_call(chain_id, hypervisor, encode_call_simple("baseUpper()")))
        current_tick = decode_int256(await eth_call(chain_id, hypervisor, encode_call_simple("currentTick()")))
        out.update({
            "base_lower_tick": base_lower,
            "base_upper_tick": base_upper,
            "current_tick": current_tick,
            "base_lower_price": tick_to_human_price(base_lower, dec0, dec1),
            "base_upper_price": tick_to_human_price(base_upper, dec0, dec1),
            "current_price": tick_to_human_price(current_tick, dec0, dec1),
            "in_range": base_lower <= current_tick <= base_upper,
        })
    except Exception as e:
        logger.debug(f"gamma range read falhou (não-fatal): {e}")
    return out


async def detect_gamma_position(
    cfg: PositionConfig,
    wallet: str,
    price_fn=None,
    apy_fn=None,
    token0_addr: Optional[str] = None,
    token1_addr: Optional[str] = None,
    token0_decimals: Optional[int] = None,
    token1_decimals: Optional[int] = None,
) -> PositionState:
    """Lê posição num Gamma Hypervisor.

    token0/token1 e decimals são lidos on-chain quando não injetados
    (injeção mantida para testes).
    """
    proto = ProtocolKind.GAMMA_HYPERVISOR.value
    if price_fn is None:
        price_fn = fetch_price_defillama
    if apy_fn is None:
        apy_fn = _fetch_gamma_apy_defillama

    if cfg.contract_address == ZERO_ADDRESS:
        return make_empty_state(cfg, proto, "placeholder address — configure o hypervisor real",
                                apy=GAMMA_APY_FALLBACK)

    try:
        shares = decode_uint256(await eth_call(cfg.chain_id, cfg.contract_address, encode_call_balanceOf(wallet)))
        if shares == 0:
            return make_empty_state(cfg, proto, "zero balance (posição não encontrada na wallet)",
                                    apy=GAMMA_APY_FALLBACK)
        total_supply = decode_uint256(await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("totalSupply()")))
        if total_supply == 0:
            return make_empty_state(cfg, proto, "total supply zero", apy=GAMMA_APY_FALLBACK)
        amt0_raw, amt1_raw = decode_uint256_pair(
            await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("getTotalAmounts()"))
        )
        if token0_addr is None:
            token0_addr = decode_address(await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("token0()")))
        if token1_addr is None:
            token1_addr = decode_address(await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("token1()")))
        if token0_decimals is None:
            token0_decimals = decode_uint256(await eth_call(cfg.chain_id, token0_addr, encode_call_simple("decimals()"))) or 18
        if token1_decimals is None:
            token1_decimals = decode_uint256(await eth_call(cfg.chain_id, token1_addr, encode_call_simple("decimals()"))) or 18
    except Exception as e:
        logger.warning(f"gamma on-chain read falhou: {e}")
        return make_empty_state(cfg, proto, f"rpc_err:{type(e).__name__}", apy=GAMMA_APY_FALLBACK)

    share_ratio = shares / total_supply
    user_amt0 = (amt0_raw * shares) / total_supply / (10 ** token0_decimals)
    user_amt1 = (amt1_raw * shares) / total_supply / (10 ** token1_decimals)

    price0 = await price_fn(cfg.chain_id, token0_addr)
    price1 = await price_fn(cfg.chain_id, token1_addr)
    if not price0 or not price1:
        missing = "token0" if not price0 else "token1"
        return make_empty_state(cfg, proto, f"price unavailable ({missing} via DeFiLlama)",
                                apy=GAMMA_APY_FALLBACK)

    current_value_usd = user_amt0 * price0 + user_amt1 * price1

    apy_live = await apy_fn(cfg.contract_address)
    if apy_live is not None and apy_live > 0:
        apy, apy_source = float(apy_live), "live"
    else:
        apy, apy_source = GAMMA_APY_FALLBACK, "fallback"

    # Lado volátil: o token cujo preço USD está mais longe de $1. Em pools
    # cbBTC/USDC na Base o USDC é token0 (ordenação por address!) — o delta
    # do hedge e os preços de range exibidos devem seguir o VOLÁTIL, nunca
    # assumir token0.
    volatile_is_t0 = abs(price0 - 1.0) >= abs(price1 - 1.0)

    range_data = await _read_range_data(cfg.chain_id, cfg.contract_address, token0_decimals, token1_decimals)
    if range_data and not volatile_is_t0:
        # preço humano do tick = token1 por token0; se o volátil é token1,
        # exibimos USD-por-volátil invertendo (e trocando lower/upper)
        lo, up, cur = (range_data.get("base_lower_price"),
                       range_data.get("base_upper_price"),
                       range_data.get("current_price"))
        if lo and up and cur:
            range_data["base_lower_price"] = 1.0 / up
            range_data["base_upper_price"] = 1.0 / lo
            range_data["current_price"] = 1.0 / cur
    out_of_range = range_data.get("in_range") is False

    pnl_usd = current_value_usd - cfg.principal_usd
    pnl_pct = (pnl_usd / cfg.principal_usd * 100) if cfg.principal_usd > 0 else 0.0
    status = compute_status(pnl_pct=pnl_pct, current_value_usd=current_value_usd,
                            out_of_range=out_of_range)

    return PositionState(
        position_id=cfg.position_id,
        protocol=proto,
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
            "token0_addr": token0_addr, "token1_addr": token1_addr,
            "token0_decimals": token0_decimals, "token1_decimals": token1_decimals,
            "apy_source": apy_source,
            "volatile_token": "token0" if volatile_is_t0 else "token1",
            "volatile_qty": user_amt0 if volatile_is_t0 else user_amt1,
            "volatile_price_usd": price0 if volatile_is_t0 else price1,
            "stable_qty": user_amt1 if volatile_is_t0 else user_amt0,
            "stable_price_usd": price1 if volatile_is_t0 else price0,
            **range_data,
        },
    )
