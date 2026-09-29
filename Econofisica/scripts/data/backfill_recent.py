"""
Fecha o gap entre o candle 5m mais recente em cache e agora.

`download_base_5m` só caminha para trás a partir do candle mais ANTIGO, então
um sistema parado por meses nunca recupera o presente. Em 2026-09-28 a base
estava em 2026-02-23 — 7 meses de defasagem — e nenhum código existente
conseguia fechar isso.

Uso:
    python scripts/data/backfill_recent.py [SYMBOL ...]
"""
import asyncio
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.core.data.central import backfill_recent_5m  # noqa: E402

DEFAULT_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT"]


def _fmt(ms):
    if not ms:
        return "-"
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


async def main(symbols):
    for sym in symbols:
        print(f"[{sym}] backfill...", flush=True)
        r = await backfill_recent_5m(sym)
        span_days = (r["newest_ms"] - r["oldest_ms"]) / 86_400_000 if r["oldest_ms"] else 0
        print(
            f"[{sym}] +{r['rows_sent']} enviados | total {r['total_in_db']} | "
            f"{_fmt(r['oldest_ms'])} -> {_fmt(r['newest_ms'])} ({span_days:.1f}d)",
            flush=True,
        )


if __name__ == "__main__":
    syms = sys.argv[1:] or DEFAULT_SYMBOLS
    asyncio.run(main([s.upper() for s in syms]))
