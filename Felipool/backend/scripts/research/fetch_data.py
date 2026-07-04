"""Busca dados históricos reais p/ backtest LP+hedge. Salva JSONs no scratchpad."""
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

OUT_DIR = Path(__file__).parent
DAYS = 730


async def fetch_btc_daily(s: aiohttp.ClientSession):
    """Closes diários BTCUSDT — Bybit v5 (fallback Binance)."""
    # Bybit: max 1000 velas por chamada; D interval
    try:
        url = "https://api.bybit.com/v5/market/kline"
        params = {"category": "linear", "symbol": "BTCUSDT", "interval": "D", "limit": str(DAYS + 5)}
        async with s.get(url, params=params) as r:
            body = await r.json()
        rows = body["result"]["list"]  # [ts_ms, open, high, low, close, vol, turnover] DESC
        out = [{"ts": int(x[0]), "close": float(x[4]), "high": float(x[2]), "low": float(x[3])}
               for x in rows]
        out.sort(key=lambda x: x["ts"])
        if len(out) >= 300:
            return out, "bybit"
    except Exception as e:
        print("bybit falhou:", e)
    # Binance fallback
    url = "https://api.binance.com/api/v3/klines"
    params = {"symbol": "BTCUSDT", "interval": "1d", "limit": str(DAYS + 5)}
    async with s.get(url, params=params) as r:
        rows = await r.json()
    out = [{"ts": int(x[0]), "close": float(x[4]), "high": float(x[2]), "low": float(x[3])}
           for x in rows]
    return out, "binance"


async def fetch_hl_funding(s: aiohttp.ClientSession):
    """Funding BTC do Hyperliquid, horário, paginado (1 ano)."""
    url = "https://api.hyperliquid.xyz/info"
    start = int((time.time() - DAYS * 86400) * 1000)
    all_rows = []
    cursor = start
    for _ in range(40):  # ~500/req * 40 = 20k >> 8760
        payload = {"type": "fundingHistory", "coin": "BTC", "startTime": cursor}
        async with s.post(url, json=payload) as r:
            if r.status != 200:
                print("HL funding status", r.status)
                break
            rows = await r.json()
        if not rows:
            break
        all_rows.extend(rows)
        last_ts = rows[-1]["time"]
        if last_ts <= cursor:
            break
        cursor = last_ts + 1
        if last_ts > time.time() * 1000 - 3600_000:
            break
        await asyncio.sleep(0.15)
    # dedup + sort
    seen = {}
    for row in all_rows:
        seen[row["time"]] = float(row["fundingRate"])
    out = [{"ts": t, "rate": r} for t, r in sorted(seen.items())]
    return out


async def fetch_fee_apr(s: aiohttp.ClientSession, pool_id: str):
    """Série diária de APY do pool via DeFiLlama /chart/{pool}."""
    url = f"https://yields.llama.fi/chart/{pool_id}"
    async with s.get(url) as r:
        body = await r.json()
    data = body.get("data") or []
    out = []
    for d in data:
        out.append({"ts": d.get("timestamp"), "apy": d.get("apy"),
                    "apyBase": d.get("apyBase"), "tvl": d.get("tvlUsd")})
    return out


async def main():
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as s:
        btc, src = await fetch_btc_daily(s)
        print(f"BTC daily: {len(btc)} velas via {src}; "
              f"{datetime.fromtimestamp(btc[0]['ts']/1000, tz=timezone.utc):%Y-%m-%d} .. "
              f"{datetime.fromtimestamp(btc[-1]['ts']/1000, tz=timezone.utc):%Y-%m-%d}; "
              f"close atual {btc[-1]['close']:,.0f}")
        (OUT_DIR / "btc_daily.json").write_text(json.dumps({"source": src, "rows": btc}))

        fund = await fetch_hl_funding(s)
        if fund:
            rates = [f["rate"] for f in fund]
            ann = sum(rates) / len(rates) * 24 * 365
            neg = sum(1 for x in rates if x < 0) / len(rates)
            print(f"HL funding: {len(fund)} pontos horários; média anualizada {ann*100:.2f}%; "
                  f"{neg*100:.1f}% das horas negativo")
            (OUT_DIR / "hl_funding.json").write_text(json.dumps(fund))
        else:
            print("HL funding: FALHOU")

        # Uniswap v3 USDC-CBBTC Base (TVL ~$8.3M) + Aerodrome slipstream (maior)
        for name, pid in [("univ3_cbbtc_usdc_base", "9c3c95ef-5e04-4c75-b7ec-6a59a9ea904b"),
                          ("aero_cbbtc_usdc_base", "ff82c362-dea1-4946-b3b1-92ebd5100b1e")]:
            try:
                apr = await fetch_fee_apr(s, pid)
                bases = [x["apyBase"] for x in apr if x.get("apyBase") is not None]
                print(f"{name}: {len(apr)} dias; apyBase médio {sum(bases)/len(bases):.2f}% "
                      f"(min {min(bases):.2f} max {max(bases):.2f})" if bases else f"{name}: sem apyBase")
                (OUT_DIR / f"feeapr_{name}.json").write_text(json.dumps(apr))
            except Exception as e:
                print(f"{name} FALHOU: {e}")

asyncio.run(main())
