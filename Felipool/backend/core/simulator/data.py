"""Dados históricos reais para o simulador — fetch + cache em disco.

Fontes (as mesmas da validação de 2026-07-04):
- Klines diários: Bybit v5 (fallback Binance)
- Funding horário: Hyperliquid /info fundingHistory (paginado)
- Fee APR diário do pool: DeFiLlama yields /chart/{pool_id} (apyBase = só fees)

Cache: backend/data/sim_cache/{pair}_{pool}.json, TTL 24h (env SIM_CACHE_TTL_H).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import aiohttp

logger = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "sim_cache"
CACHE_TTL_S = int(os.getenv("SIM_CACHE_TTL_H", "24")) * 3600
FETCH_DAYS = 730

# Registry de pares suportados. pool ids = DeFiLlama yields (verificados 2026-07-04).
PAIRS: dict[str, dict[str, Any]] = {
    "cbBTC/USDC": {
        "kline_symbol": "BTCUSDT",
        "hl_coin": "BTC",
        "pools": {
            "uniswap_v3_base": {
                "label": "Uniswap v3 (Base, TVL ~$8M)",
                "llama_id": "9c3c95ef-5e04-4c75-b7ec-6a59a9ea904b",
            },
            "aerodrome_base": {
                "label": "Aerodrome Slipstream (Base, TVL ~$9M) — fees a verificar",
                "llama_id": "ff82c362-dea1-4946-b3b1-92ebd5100b1e",
            },
        },
    },
    "ETH/USDC": {
        "kline_symbol": "ETHUSDT",
        "hl_coin": "ETH",
        "pools": {
            "uniswap_v3_base": {
                "label": "Uniswap v3 (Base, TVL ~$98M)",
                "llama_id": "b99bcdf5-1350-4269-981e-0e9b5cccb007",
            },
            "aerodrome_base": {
                "label": "Aerodrome Slipstream (Base, TVL ~$9M)",
                "llama_id": "10137e20-efbc-4e15-a733-17ecb52c48e8",
            },
        },
    },
}


def _day_key(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")


async def _fetch_klines(s: aiohttp.ClientSession, symbol: str) -> list[dict]:
    try:
        url = "https://api.bybit.com/v5/market/kline"
        params = {"category": "linear", "symbol": symbol, "interval": "D",
                  "limit": str(min(1000, FETCH_DAYS + 5))}
        async with s.get(url, params=params) as r:
            body = await r.json()
        rows = body["result"]["list"]
        out = [{"ts": int(x[0]), "close": float(x[4])} for x in rows]
        out.sort(key=lambda x: x["ts"])
        if len(out) >= 300:
            return out
    except Exception as e:
        logger.warning(f"bybit klines {symbol} falhou: {e}")
    url = "https://api.binance.com/api/v3/klines"
    params = {"symbol": symbol, "interval": "1d", "limit": str(FETCH_DAYS + 5)}
    async with s.get(url, params=params) as r:
        rows = await r.json()
    return [{"ts": int(x[0]), "close": float(x[4])} for x in rows]


async def _fetch_hl_funding(s: aiohttp.ClientSession, coin: str) -> list[dict]:
    url = "https://api.hyperliquid.xyz/info"
    cursor = int((time.time() - FETCH_DAYS * 86400) * 1000)
    seen: dict[int, float] = {}
    for _ in range(50):
        payload = {"type": "fundingHistory", "coin": coin, "startTime": cursor}
        async with s.post(url, json=payload) as r:
            if r.status != 200:
                break
            rows = await r.json()
        if not rows:
            break
        for row in rows:
            seen[row["time"]] = float(row["fundingRate"])
        last = rows[-1]["time"]
        if last <= cursor:
            break
        cursor = last + 1
        if last > time.time() * 1000 - 3600_000:
            break
        await asyncio.sleep(0.12)
    return [{"ts": t, "rate": r} for t, r in sorted(seen.items())]


async def _fetch_fee_series(s: aiohttp.ClientSession, llama_id: str) -> list[dict]:
    url = f"https://yields.llama.fi/chart/{llama_id}"
    async with s.get(url) as r:
        body = await r.json()
    return [{"ts": d.get("timestamp"), "apyBase": d.get("apyBase")}
            for d in (body.get("data") or [])]


def _cache_path(pair_key: str, pool_key: str) -> Path:
    safe = pair_key.replace("/", "-")
    return CACHE_DIR / f"{safe}__{pool_key}.json"


async def load_market(pair_key: str, pool_key: str, refresh: bool = False) -> dict:
    """Série diária mesclada {date, close, fee_apr, funding} + meta.

    Usa cache em disco (TTL 24h); um fetch frio leva ~20-40s (funding paginado).
    """
    if pair_key not in PAIRS:
        raise ValueError(f"par não suportado: {pair_key}")
    pair = PAIRS[pair_key]
    if pool_key not in pair["pools"]:
        raise ValueError(f"pool não suportado p/ {pair_key}: {pool_key}")

    cp = _cache_path(pair_key, pool_key)
    if not refresh and cp.exists():
        try:
            cached = json.loads(cp.read_text())
            if time.time() - cached.get("fetched_at", 0) < CACHE_TTL_S:
                return cached
        except Exception:
            pass

    llama_id = pair["pools"][pool_key]["llama_id"]
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=90)) as s:
        klines, funding, fees = await asyncio.gather(
            _fetch_klines(s, pair["kline_symbol"]),
            _fetch_hl_funding(s, pair["hl_coin"]),
            _fetch_fee_series(s, llama_id),
        )

    funding_by_day: dict[str, float] = {}
    for f in funding:
        d = _day_key(f["ts"])
        funding_by_day[d] = funding_by_day.get(d, 0.0) + f["rate"]

    fee_by_day = {r["ts"][:10]: r["apyBase"] for r in fees
                  if r.get("apyBase") is not None and r.get("ts")}

    series = []
    for k in klines:
        d = _day_key(k["ts"])
        if d in fee_by_day:
            series.append({"date": d, "close": k["close"],
                           "fee_apr": fee_by_day[d],
                           "funding": funding_by_day.get(d, 0.0)})

    out = {
        "pair": pair_key, "pool": pool_key,
        "fetched_at": time.time(),
        "fetched_at_iso": datetime.now(timezone.utc).isoformat(),
        "series": series,
        "sources": {"klines": pair["kline_symbol"], "funding": f"hyperliquid:{pair['hl_coin']}",
                    "fees": f"defillama:{llama_id}"},
    }
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(out))
    logger.info(f"sim data {pair_key}/{pool_key}: {len(series)} dias cacheados")
    return out


def make_windows(series: list[dict]) -> list[dict]:
    """Janelas de regime: últimos 12m, período anterior, e o total.

    Rotuladas com o movimento real do ativo — o simulador NÃO esconde regime.
    """
    if not series:
        return []
    out = []
    n = len(series)
    cut = max(0, n - 365)

    def _mk(key, label, rows):
        if len(rows) < 30:
            return None
        move = (rows[-1]["close"] / rows[0]["close"] - 1) * 100
        fees = sum(r["fee_apr"] for r in rows) / len(rows)
        fund = sum(r["funding"] for r in rows) / len(rows) * 365 * 100
        return {"key": key, "label": label, "start": rows[0]["date"], "end": rows[-1]["date"],
                "days": len(rows), "asset_move_pct": round(move, 1),
                "fee_apr_mean_pct": round(fees, 1), "funding_ann_pct": round(fund, 2)}

    for w in (_mk("last_12m", "Últimos 12 meses", series[cut:]),
              _mk("prev_period", "Período anterior", series[:cut]),
              _mk("full", "Histórico completo", series)):
        if w:
            out.append(w)
    return out


def slice_window(series: list[dict], window_key: str) -> list[dict]:
    n = len(series)
    cut = max(0, n - 365)
    if window_key == "last_12m":
        return series[cut:]
    if window_key == "prev_period":
        return series[:cut]
    return series
