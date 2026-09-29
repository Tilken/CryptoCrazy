"""
Baixa o histórico de funding rate da Bybit e persiste em SQLite.

Contexto (Semana 2): o projeto NÃO tinha dados de funding. Zero referências no
`bybit_client`, `central.py` ou `models.py`; `open_interest_5m` vazia; nenhuma
tabela de funding. A Fase 0 modelou funding como uma CONSTANTE de 0,01%/8h,
explicitamente marcada como aproximação.

Sem a série real não existe módulo de carry: a tese do carry É o funding, e a
distribuição dele (média, sinal, persistência) é a estratégia. Uma constante não
tem distribuição.

Endpoint: /v5/market/funding/history (category=linear), 200 por página,
paginação para trás via `endTime`. Intervalo de funding = 480 min (8h) nos
perpétuos lineares.

Uso:
    python scripts/data/download_funding.py [SYMBOL ...]
"""
import asyncio
import datetime as dt
import sqlite3
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "econofisica.db"
URL = "https://api.bybit.com/v5/market/funding/history"
PAGE = 200

DEFAULT_SYMBOLS = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
    "DOGEUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT",
]

DDL = """
CREATE TABLE IF NOT EXISTS funding_history (
    symbol TEXT NOT NULL,
    ts_ms  INTEGER NOT NULL,
    rate   REAL NOT NULL,
    PRIMARY KEY (symbol, ts_ms)
);
CREATE INDEX IF NOT EXISTS ix_funding_symbol_ts ON funding_history(symbol, ts_ms);
"""


def _fmt(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y-%m-%d")


async def fetch_symbol(client: httpx.AsyncClient, symbol: str, since_ms: int) -> list:
    """Pagina para trás até cobrir `since_ms`."""
    rows, end = [], None
    for _ in range(400):
        params = {"category": "linear", "symbol": symbol, "limit": PAGE}
        if end is not None:
            params["endTime"] = end
        try:
            r = await client.get(URL, params=params)
            d = r.json()
        except Exception as e:
            print(f"  [{symbol}] erro de rede: {type(e).__name__}: {e}", flush=True)
            break
        if d.get("retCode") != 0:
            print(f"  [{symbol}] retCode={d.get('retCode')} {d.get('retMsg')}", flush=True)
            break
        lst = (d.get("result") or {}).get("list") or []
        if not lst:
            break
        for it in lst:
            rows.append((symbol, int(it["fundingRateTimestamp"]), float(it["fundingRate"])))
        oldest = min(int(it["fundingRateTimestamp"]) for it in lst)
        if oldest <= since_ms:
            break
        end = oldest - 1
        await asyncio.sleep(0.12)  # rate limit
    return rows


async def main(symbols):
    con = sqlite3.connect(str(DB))
    con.executescript(DDL)
    con.commit()

    # 3 anos para trás cobre com folga a base de klines (951 dias)
    since = int((dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1100)).timestamp() * 1000)

    async with httpx.AsyncClient(timeout=25) as client:
        for sym in symbols:
            rows = await fetch_symbol(client, sym, since)
            if not rows:
                print(f"[{sym}] nada obtido", flush=True)
                continue
            con.executemany(
                "INSERT OR IGNORE INTO funding_history(symbol, ts_ms, rate) VALUES (?,?,?)", rows
            )
            con.commit()
            n, mn, mx, avg = con.execute(
                "SELECT COUNT(*), MIN(ts_ms), MAX(ts_ms), AVG(rate) FROM funding_history WHERE symbol=?",
                (sym,),
            ).fetchone()
            print(
                f"[{sym}] {n} pontos | {_fmt(mn)} -> {_fmt(mx)} | "
                f"media {avg*100:.5f}%/8h ({avg*3*365*100:.1f}%/ano)",
                flush=True,
            )
    con.close()


if __name__ == "__main__":
    syms = [s.upper() for s in sys.argv[1:]] or DEFAULT_SYMBOLS
    asyncio.run(main(syms))
