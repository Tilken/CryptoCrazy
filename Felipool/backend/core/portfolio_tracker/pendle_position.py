"""Pendle PT / YT / spot position detector.

PT/YT são ERC-20 tokens cujos endereços vêm de uma market do Pendle.
A market_id é stored em cfg.contract_address (usamos como referência),
mas precisamos do PT/YT address específico — obtido via Pendle API.

Para simplificação, estratégia híbrida:
1. Se cfg.contract_address é zero (placeholder), usar Pendle API pra
   listar markets do underlying e pegar o que match maturity.
2. balanceOf(wallet) no PT/YT específico.
3. PT valor: balance × pt_price_usd (API Pendle market.pt.price.usd).
4. YT valor: balance × yt_price_usd.

Spot sUSDe: ERC-20 balance × sUSDe price (DeFiLlama coins).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

import aiohttp

from core.portfolio_tracker.base import (
    PositionState, PositionStatus, ProtocolKind, CHAIN_NAME_BY_ID,
    eth_call, encode_call_balanceOf, encode_call_simple,
    decode_uint256, compute_status, now_iso,
)
from core.portfolio_tracker.positions_config import PositionConfig

logger = logging.getLogger(__name__)

PENDLE_API = "https://api-v2.pendle.finance/core/v1"


async def _fetch_pendle_market_for_underlying(
    chain_id: int, underlying_symbol: str, target_maturity_iso: Optional[str] = None,
) -> Optional[dict]:
    """Procura market Pendle ativo cujo nome/symbol contém underlying."""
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

    target_dt = None
    if target_maturity_iso:
        try:
            target_dt = datetime.fromisoformat(target_maturity_iso.replace("Z", "+00:00"))
        except Exception:
            target_dt = None

    candidates = []
    u_upper = (underlying_symbol or "").upper()
    for m in markets:
        name = (m.get("name") or "").upper()
        if u_upper and u_upper in name:
            candidates.append(m)

    if not candidates:
        return None

    if target_dt:
        # escolhe maturity mais próxima
        def _dist(m):
            try:
                dt = datetime.fromisoformat((m.get("expiry") or "").replace("Z", "+00:00"))
                return abs((dt - target_dt).days)
            except Exception:
                return 99999
        candidates.sort(key=_dist)
    return candidates[0]


async def _fetch_pt_yt_price_usd(chain_id: int, market_addr: str, want: str = "pt") -> float:
    """Lê preço PT ou YT via Pendle /v3/{chain}/markets/{address}/spot endpoint
    ou via market details. Fallback usa $1 como conservative para PT (close-to-par)."""
    fallback = 1.0 if want == "pt" else 0.0
    url = f"{PENDLE_API}/{chain_id}/markets/{market_addr.lower()}"
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as s:
            async with s.get(url) as r:
                if r.status != 200:
                    return fallback
                body = await r.json()
        # estrutura: body.pt.price.usd ou body.yt.price.usd
        section = body.get(want) or {}
        price_obj = section.get("price") or {}
        return float(price_obj.get("usd") or fallback)
    except Exception as e:
        logger.debug(f"Pendle PT/YT price fetch falhou: {e}")
        return fallback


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


async def _detect_pendle_token(
    cfg: PositionConfig, wallet: str, want: str, proto: str,
    market_fn=None, price_fn=None,
) -> PositionState:
    if market_fn is None:
        market_fn = _fetch_pendle_market_for_underlying
    if price_fn is None:
        price_fn = _fetch_pt_yt_price_usd

    target_iso = (cfg.extra or {}).get("maturity_iso")
    market = await market_fn(cfg.chain_id, cfg.asset_symbol, target_iso)

    if market is None:
        return _empty(cfg, proto, "no matching Pendle market")

    token_id = market.get(want)  # "1-0x..."
    if isinstance(token_id, str) and "-" in token_id:
        token_addr = token_id.split("-", 1)[1].lower()
    elif isinstance(token_id, dict):
        token_addr = (token_id.get("address") or "").lower()
    else:
        token_addr = ""

    if not token_addr:
        return _empty(cfg, proto, f"{want} address not found")

    market_addr = (market.get("address") or "").lower()
    try:
        bal_raw = decode_uint256(await eth_call(cfg.chain_id, token_addr, encode_call_balanceOf(wallet)))
        if bal_raw == 0:
            return _empty(cfg, proto, "zero balance")
        decimals_hex = await eth_call(cfg.chain_id, token_addr, encode_call_simple("decimals()"))
        decimals = decode_uint256(decimals_hex) or 18
        balance_tokens = bal_raw / (10 ** decimals)
    except Exception as e:
        logger.warning(f"Pendle {want} on-chain read falhou: {e}")
        return _empty(cfg, proto, f"rpc_err:{type(e).__name__}")

    price_usd = await price_fn(cfg.chain_id, market_addr, want=want)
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
        },
    )


async def detect_pendle_spot_position(
    cfg: PositionConfig, wallet: str, price_fn=None,
) -> PositionState:
    """sUSDe spot: ERC-20 balance × sUSDe price."""
    if price_fn is None:
        async def _price():
            return await _fetch_token_price_defillama(cfg.chain_id, cfg.contract_address)
        price_fn = _price

    try:
        bal_raw = decode_uint256(await eth_call(cfg.chain_id, cfg.contract_address, encode_call_balanceOf(wallet)))
        if bal_raw == 0:
            return _empty(cfg, ProtocolKind.PENDLE_SPOT.value, "zero balance")
        decimals_hex = await eth_call(cfg.chain_id, cfg.contract_address, encode_call_simple("decimals()"))
        decimals = decode_uint256(decimals_hex) or 18
        balance_tokens = bal_raw / (10 ** decimals)
    except Exception as e:
        logger.warning(f"Pendle spot read falhou: {e}")
        return _empty(cfg, ProtocolKind.PENDLE_SPOT.value, f"rpc_err:{type(e).__name__}")

    price = await price_fn()
    current_value_usd = balance_tokens * price
    pnl_usd = current_value_usd - cfg.principal_usd
    pnl_pct = (pnl_usd / cfg.principal_usd * 100) if cfg.principal_usd > 0 else 0.0
    status = compute_status(pnl_pct=pnl_pct, current_value_usd=current_value_usd)

    return PositionState(
        position_id=cfg.position_id, protocol=ProtocolKind.PENDLE_SPOT.value,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id, asset_symbol=cfg.asset_symbol,
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=round(current_value_usd, 4),
        unrealized_pnl_usd=round(pnl_usd, 4),
        unrealized_pnl_pct=round(pnl_pct, 4),
        apy_current=0.12,  # sUSDe Ethena APY snapshot
        status=status, last_updated=now_iso(),
        label=cfg.label,
        raw_data={"balance_tokens": balance_tokens, "price_usd": price},
    )


async def _fetch_token_price_defillama(chain_id: int, address: str) -> float:
    chain_key = {1: "ethereum", 8453: "base", 42161: "arbitrum", 10: "optimism"}.get(chain_id, "ethereum")
    url = f"https://coins.llama.fi/prices/current/{chain_key}:{address.lower()}"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(url) as r:
                if r.status != 200:
                    return 1.0
                body = await r.json()
                for v in body.get("coins", {}).values():
                    return float(v.get("price", 1.0))
    except Exception:
        pass
    return 1.0


def _empty(cfg: PositionConfig, proto: str, reason: str) -> PositionState:
    return PositionState(
        position_id=cfg.position_id, protocol=proto,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id, asset_symbol=cfg.asset_symbol,
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=0.0,
        unrealized_pnl_usd=-cfg.principal_usd,
        unrealized_pnl_pct=-100.0 if cfg.principal_usd > 0 else 0.0,
        apy_current=0.0, status=PositionStatus.UNKNOWN.value,
        last_updated=now_iso(), label=cfg.label,
        raw_data={"reason": reason},
    )
