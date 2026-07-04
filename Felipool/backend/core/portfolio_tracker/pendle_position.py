"""Pendle PT / YT / spot position detector.

PT/YT são ERC-20 tokens cujos endereços vêm de uma market do Pendle.
Estratégia híbrida:
1. Se cfg.contract_address é zero (placeholder), usar Pendle API pra
   listar markets do underlying e pegar o que match maturity (distância
   máxima 30 dias — nunca valorar contra o market errado).
2. balanceOf(wallet) no PT/YT específico.
3. PT valor: balance × pt_price_usd (API Pendle market.pt.price.usd).
4. YT valor: balance × yt_price_usd.

Spot sUSDe: ERC-20 balance × sUSDe price (DeFiLlama coins).

Falha de preço/API → estado untracked (P&L 0), nunca preço inventado.
Maturity vencida → EXPIRED com instrução de resgate (não "posição sumiu").
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

import aiohttp

from core.portfolio_tracker.base import (
    PositionState, PositionStatus, ProtocolKind, CHAIN_NAME_BY_ID,
    eth_call, encode_call_balanceOf, encode_call_simple,
    decode_uint256, compute_status, now_iso, make_empty_state,
    fetch_price_defillama, fetch_yields_pools,
)
from core.portfolio_tracker.positions_config import PositionConfig

logger = logging.getLogger(__name__)

PENDLE_API = "https://api-v2.pendle.finance/core/v1"
MAX_MATURITY_DISTANCE_DAYS = 30
SUSDE_APY_FALLBACK = 0.12  # último recurso quando DeFiLlama yields falha


def _parse_iso(iso: Optional[str]) -> Optional[datetime]:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except Exception:
        return None


def _days_to_maturity(maturity_iso: Optional[str]) -> Optional[float]:
    dt = _parse_iso(maturity_iso)
    if dt is None:
        return None
    return (dt - datetime.now(timezone.utc)).total_seconds() / 86400.0


async def _fetch_pendle_market_for_underlying(
    chain_id: int, underlying_symbol: str, target_maturity_iso: Optional[str] = None,
) -> Optional[dict]:
    """Procura market Pendle ativo cujo nome contém underlying, com maturity
    a no máximo MAX_MATURITY_DISTANCE_DAYS do alvo."""
    url = f"{PENDLE_API}/{chain_id}/markets/active"
    params = {"limit": "100", "order_by": "liquidity:-1"}
    try:
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as s:
            async with s.get(url, params=params) as r:
                if r.status != 200:
                    return None
                body = await r.json()
        markets = body.get("markets") or []
    except Exception as e:
        logger.debug(f"Pendle markets fetch falhou: {e}")
        return None

    target_dt = _parse_iso(target_maturity_iso)

    candidates = []
    u_upper = (underlying_symbol or "").upper()
    for m in markets:
        name = (m.get("name") or "").upper()
        if u_upper and u_upper in name:
            candidates.append(m)

    if not candidates:
        return None

    if target_dt:
        def _dist(m):
            dt = _parse_iso(m.get("expiry") or "")
            if dt is None:
                return 99999
            return abs((dt - target_dt).days)
        candidates.sort(key=_dist)
        # Nunca escolher silenciosamente um market de outra maturity
        if _dist(candidates[0]) > MAX_MATURITY_DISTANCE_DAYS:
            logger.warning(
                f"Pendle: nenhum market {u_upper} a <{MAX_MATURITY_DISTANCE_DAYS}d "
                f"da maturity alvo {target_maturity_iso} (mais próximo: {_dist(candidates[0])}d)"
            )
            return None
    return candidates[0]


async def _fetch_pt_yt_price_usd(chain_id: int, market_addr: str, want: str = "pt") -> Optional[float]:
    """Lê preço PT ou YT via Pendle market details. None em falha."""
    url = f"{PENDLE_API}/{chain_id}/markets/{market_addr.lower()}"
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as s:
            async with s.get(url) as r:
                if r.status != 200:
                    return None
                body = await r.json()
        section = body.get(want) or {}
        price_obj = section.get("price") or {}
        price = price_obj.get("usd")
        return float(price) if price is not None else None
    except Exception as e:
        logger.debug(f"Pendle PT/YT price fetch falhou: {e}")
        return None


async def detect_pendle_pt_position(
    cfg: PositionConfig, wallet: str,
    market_fn=None, price_fn=None,
) -> PositionState:
    """PT detector. cfg.extra['maturity_iso'] orienta busca."""
    return await _detect_pendle_token(
        cfg, wallet, want="pt", proto=ProtocolKind.PENDLE_PT.value,
        market_fn=market_fn, price_fn=price_fn,
    )


async def detect_pendle_yt_position(
    cfg: PositionConfig, wallet: str,
    market_fn=None, price_fn=None,
) -> PositionState:
    return await _detect_pendle_token(
        cfg, wallet, want="yt", proto=ProtocolKind.PENDLE_YT.value,
        market_fn=market_fn, price_fn=price_fn,
    )


def _maturity_raw(cfg: PositionConfig) -> dict:
    """Metadata de maturity para alertas (maturity_near em alerts.py)."""
    iso = (cfg.extra or {}).get("maturity_iso")
    out = {}
    if iso:
        out["maturity_iso"] = iso
        days = _days_to_maturity(iso)
        if days is not None:
            out["days_to_maturity"] = round(days, 2)
    return out


async def _detect_pendle_token(
    cfg: PositionConfig, wallet: str, want: str, proto: str,
    market_fn=None, price_fn=None,
) -> PositionState:
    if market_fn is None:
        market_fn = _fetch_pendle_market_for_underlying
    if price_fn is None:
        price_fn = _fetch_pt_yt_price_usd

    target_iso = (cfg.extra or {}).get("maturity_iso")
    maturity_meta = _maturity_raw(cfg)

    # Maturity já passou → resgate manual, não "posição sumiu"
    days = maturity_meta.get("days_to_maturity")
    if days is not None and days < 0:
        state = make_empty_state(
            cfg, proto,
            f"maturity vencida em {target_iso[:10]} — resgatar {want.upper()} manualmente no Pendle",
            status=PositionStatus.EXPIRED.value,
        )
        state.raw_data.update(maturity_meta)
        return state

    market = await market_fn(cfg.chain_id, cfg.asset_symbol, target_iso)

    if market is None:
        state = make_empty_state(cfg, proto, "no matching Pendle market")
        state.raw_data.update(maturity_meta)
        return state

    token_id = market.get(want)  # "1-0x..."
    if isinstance(token_id, str) and "-" in token_id:
        token_addr = token_id.split("-", 1)[1].lower()
    elif isinstance(token_id, dict):
        token_addr = (token_id.get("address") or "").lower()
    else:
        token_addr = ""

    if not token_addr:
        state = make_empty_state(cfg, proto, f"{want} address not found")
        state.raw_data.update(maturity_meta)
        return state

    market_addr = (market.get("address") or "").lower()
    try:
        bal_raw = decode_uint256(await eth_call(cfg.chain_id, token_addr, encode_call_balanceOf(wallet)))
        if bal_raw == 0:
            state = make_empty_state(cfg, proto, "zero balance (posição não encontrada na wallet)")
            state.raw_data.update(maturity_meta)
            return state
        decimals_hex = await eth_call(cfg.chain_id, token_addr, encode_call_simple("decimals()"))
        decimals = decode_uint256(decimals_hex) or 18
        balance_tokens = bal_raw / (10 ** decimals)
    except Exception as e:
        logger.warning(f"Pendle {want} on-chain read falhou: {e}")
        state = make_empty_state(cfg, proto, f"rpc_err:{type(e).__name__}")
        state.raw_data.update(maturity_meta)
        return state

    price_usd = await price_fn(cfg.chain_id, market_addr, want=want)
    if price_usd is None:
        state = make_empty_state(cfg, proto, f"{want} price unavailable (Pendle API)")
        state.raw_data.update(maturity_meta)
        return state

    current_value_usd = balance_tokens * price_usd

    details = market.get("details") or {}
    implied_apy = float(details.get("impliedApy") or 0.0)
    # YT APY menos linear; tomamos pendleApy + underlyingApy como melhor proxy
    if want == "yt":
        underlying_apy = float(details.get("underlyingApy") or 0)
        pendle_apy = float(details.get("pendleApy") or 0)
        apy = max(0.0, underlying_apy + pendle_apy)
    else:
        apy = implied_apy
    apy_source = "live" if apy > 0 else "fallback"

    pnl_usd = current_value_usd - cfg.principal_usd
    pnl_pct = (pnl_usd / cfg.principal_usd * 100) if cfg.principal_usd > 0 else 0.0
    status = compute_status(pnl_pct=pnl_pct, current_value_usd=current_value_usd)

    return PositionState(
        position_id=cfg.position_id, protocol=proto,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id, asset_symbol=cfg.asset_symbol,
        contract_address=token_addr,
        principal_usd=cfg.principal_usd,
        current_value_usd=round(current_value_usd, 4),
        unrealized_pnl_usd=round(pnl_usd, 4),
        unrealized_pnl_pct=round(pnl_pct, 4),
        apy_current=apy, status=status, last_updated=now_iso(),
        label=cfg.label,
        raw_data={
            "market_addr": market_addr, "token_addr": token_addr,
            "balance_tokens": balance_tokens, "price_usd": price_usd,
            "implied_apy": implied_apy, "want": want,
            "apy_source": apy_source,
            **maturity_meta,
        },
    )


async def _fetch_susde_apy() -> Optional[float]:
    """APY live do sUSDe (Ethena) via DeFiLlama yields. None em falha."""
    pools = await fetch_yields_pools()
    if not pools:
        return None
    for p in pools:
        proj = (p.get("project") or "").lower()
        sym = (p.get("symbol") or "").upper()
        if "ethena" in proj and sym == "SUSDE":
            apy = (p.get("apy") or p.get("apyBase") or 0) / 100.0
            return float(apy) if apy > 0 else None
    return None


async def detect_pendle_spot_position(
    cfg: PositionConfig, wallet: str, price_fn=None, apy_fn=None,
) -> PositionState:
    """sUSDe spot: ERC-20 balance × sUSDe price."""
    proto = ProtocolKind.PENDLE_SPOT.value
    if price_fn is None:
        async def _price():
            return await fetch_price_defillama(cfg.chain_id, cfg.contract_address)
        price_fn = _price
    if apy_fn is None:
        apy_fn = _fetch_susde_apy

    try:
        bal_raw = decode_uint256(await eth_call(cfg.chain_id, cfg.contract_address, encode_call_balanceOf(wallet)))
        if bal_raw == 0:
            return make_empty_state(cfg, proto, "zero balance (posição não encontrada na wallet)")
        decimals_hex = await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("decimals()"))
        decimals = decode_uint256(decimals_hex) or 18
        balance_tokens = bal_raw / (10 ** decimals)
    except Exception as e:
        logger.warning(f"Pendle spot read falhou: {e}")
        return make_empty_state(cfg, proto, f"rpc_err:{type(e).__name__}")

    price = await price_fn()
    if price is None or price <= 0:
        return make_empty_state(cfg, proto, "price unavailable (DeFiLlama)")

    apy_live = await apy_fn()
    if apy_live is not None and apy_live > 0:
        apy, apy_source = float(apy_live), "live"
    else:
        apy, apy_source = SUSDE_APY_FALLBACK, "fallback"

    current_value_usd = balance_tokens * price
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
        apy_current=apy,
        status=status, last_updated=now_iso(),
        label=cfg.label,
        raw_data={"balance_tokens": balance_tokens, "price_usd": price, "apy_source": apy_source},
    )
