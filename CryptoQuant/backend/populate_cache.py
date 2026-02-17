#!/usr/bin/env python3
"""
populate_cache.py — Download and cache 2-3 years of 1-minute OHLCV data.

Features:
  - Chunked download (7 days at a time → ~10k candles per chunk)
  - Resume-safe: checks SQLite for the latest cached timestamp and continues
  - Bulk INSERT OR IGNORE for fast writes (bypasses async ORM overhead)
  - After 1m is fully downloaded, resamples to 5m/15m/1h/4h/1d
  - Progress bar + ETA via tqdm (falls back to print if tqdm missing)
  - Configurable retry with exponential backoff
  - Ctrl+C safe: partial data already in DB is preserved

Usage:
    cd CryptoQuant/backend
    python populate_cache.py                     # defaults: BTCUSDT ETHUSDT, 730 days
    python populate_cache.py --symbols BTCUSDT --days 1095
    python populate_cache.py --symbols BTCUSDT ETHUSDT SOLUSDT --days 365
"""

import sys
import os
import time
import argparse
import sqlite3
import logging
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Optional, Tuple, Dict

import numpy as np
import pandas as pd
import requests

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
_THIS_DIR = Path(__file__).resolve().parent          # backend/
_WORKSPACE = _THIS_DIR.parents[1]                    # CryptoCrazy/
for _p in (str(_WORKSPACE), str(_THIS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DB_PATH = _THIS_DIR.parent / "data" / "cryptoquant.db"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("populate_cache")

# ---------------------------------------------------------------------------
# Bybit v5 kline fetcher (slim, standalone)
# ---------------------------------------------------------------------------
BYBIT_URL = "https://api.bybit.com/v5/market/kline"

INTERVAL_MAP = {
    "1m": "1", "3m": "3", "5m": "5", "15m": "15", "30m": "30",
    "1h": "60", "2h": "120", "4h": "240", "6h": "360", "12h": "720",
    "1d": "D",
}

INTERVAL_SECONDS = {
    "1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400,
}

RESAMPLE_RULES = {
    "5m": "5min", "15m": "15min", "1h": "1h", "4h": "4h", "1d": "1D",
}

MAX_PER_REQUEST = 200          # Bybit hard limit
SLEEP_BETWEEN = 0.12           # ~8 req/s (under Bybit rate limit of 10/s)
MAX_RETRIES = 5
CHUNK_DAYS = 7                 # download one week at a time


def _fetch_klines(
    session: requests.Session,
    symbol: str,
    bybit_interval: str,
    start_ms: int,
    end_ms: int,
) -> List[list]:
    """Fetch ALL klines in [start_ms, end_ms] via backward pagination."""
    all_klines: List[list] = []
    cursor_end = end_ms

    while True:
        params = {
            "category": "spot",
            "symbol": symbol,
            "interval": bybit_interval,
            "start": start_ms,
            "end": cursor_end,
            "limit": MAX_PER_REQUEST,
        }

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = session.get(BYBIT_URL, params=params, timeout=15)
                resp.raise_for_status()
                data = resp.json()
                if data.get("retCode") != 0:
                    raise RuntimeError(data.get("retMsg", "unknown"))
                break
            except Exception as exc:
                if attempt == MAX_RETRIES:
                    raise
                wait = 2 ** attempt
                log.warning("  retry %d/%d after %ds (%s)", attempt, MAX_RETRIES, wait, exc)
                time.sleep(wait)

        klines = data.get("result", {}).get("list", [])
        if not klines:
            break

        # Bybit returns newest first → reverse to oldest first
        klines.reverse()
        all_klines.extend(klines)

        oldest_ts = int(klines[0][0])
        if oldest_ts <= start_ms:
            break  # reached requested start

        # move cursor before the oldest kline we just received
        cursor_end = oldest_ts - 1

        time.sleep(SLEEP_BETWEEN)

    return all_klines


# ---------------------------------------------------------------------------
# SQLite helpers (synchronous, for maximum bulk-insert speed)
# ---------------------------------------------------------------------------
def _ensure_table(conn: sqlite3.Connection):
    """Create market_data table if it doesn't exist (matches ORM model)."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS market_data (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol      TEXT    NOT NULL,
            interval    TEXT    NOT NULL,
            exchange    TEXT    DEFAULT 'bybit',
            timestamp   INTEGER NOT NULL,
            open        REAL    NOT NULL,
            high        REAL    NOT NULL,
            low         REAL    NOT NULL,
            close       REAL    NOT NULL,
            volume      REAL    NOT NULL,
            created_at  TEXT    DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(symbol, interval, timestamp)
        )
    """)
    # indices matching the ORM
    conn.execute("CREATE INDEX IF NOT EXISTS ix_market_data_symbol ON market_data(symbol)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_market_data_interval ON market_data(interval)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_market_data_timestamp ON market_data(timestamp)")
    conn.commit()


def _get_timestamp_range(
    conn: sqlite3.Connection, symbol: str, interval: str,
) -> Tuple[Optional[int], Optional[int]]:
    """Return (min_timestamp, max_timestamp) already cached, or (None, None)."""
    row = conn.execute(
        "SELECT MIN(timestamp), MAX(timestamp) FROM market_data WHERE symbol=? AND interval=?",
        (symbol, interval),
    ).fetchone()
    if row and row[0] is not None:
        return row[0], row[1]
    return None, None


def _get_count(conn: sqlite3.Connection, symbol: str, interval: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM market_data WHERE symbol=? AND interval=?",
        (symbol, interval),
    ).fetchone()
    return row[0] if row else 0


def _bulk_insert(conn: sqlite3.Connection, rows: List[tuple]):
    """INSERT OR IGNORE many rows at once (fast batch)."""
    if not rows:
        return
    conn.executemany(
        """INSERT OR IGNORE INTO market_data
           (symbol, interval, exchange, timestamp, open, high, low, close, volume)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Download logic (chunked + resumable)
# ---------------------------------------------------------------------------
def download_1m_chunked(
    conn: sqlite3.Connection,
    symbol: str,
    total_days: int,
    session: requests.Session,
) -> int:
    """
    Download 1m data in CHUNK_DAYS-wide windows. Automatically resumes from
    the latest timestamp already in the database.

    Returns total new candles inserted.
    """
    bybit_interval = INTERVAL_MAP["1m"]
    interval_sec = INTERVAL_SECONDS["1m"]

    now = datetime.utcnow()
    desired_start = now - timedelta(days=total_days)

    # Build list of (start, end) windows that still need downloading.
    # Existing cache may cover only a recent slice; we need to fill the
    # historical gap AND the forward gap.
    min_ts, max_ts = _get_timestamp_range(conn, symbol, "1m")
    existing = _get_count(conn, symbol, "1m")

    windows: List[Tuple[datetime, datetime]] = []

    if min_ts is None:
        # No data at all → download full range
        windows.append((desired_start, now))
    else:
        cached_start = datetime.utcfromtimestamp(min_ts)
        cached_end = datetime.utcfromtimestamp(max_ts)
        log.info(
            "  %s 1m cache: %s candles  [%s → %s]",
            symbol, f"{existing:,}",
            cached_start.strftime("%Y-%m-%d"),
            cached_end.strftime("%Y-%m-%d"),
        )
        # Gap 1: historical data before cached range
        if desired_start < cached_start - timedelta(hours=2):
            windows.append((desired_start, cached_start - timedelta(seconds=interval_sec)))
        # Gap 2: recent data after cached range
        if cached_end < now - timedelta(hours=2):
            windows.append((cached_end + timedelta(seconds=interval_sec), now))

    if not windows:
        log.info("  %s 1m is already up to date", symbol)
        return 0

    total_new = 0
    total_seconds = sum((w[1] - w[0]).total_seconds() for w in windows)

    try:
        from tqdm import tqdm
        pbar = tqdm(
            total=int(total_seconds),
            unit="s",
            desc=f"  {symbol} 1m",
            bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}s [{elapsed}<{remaining}]",
        )
    except ImportError:
        pbar = None

    for win_start, win_end in windows:
        chunk_start = win_start
        while chunk_start < win_end:
            chunk_end = min(chunk_start + timedelta(days=CHUNK_DAYS), win_end)

            start_ms = int(chunk_start.timestamp() * 1000)
            end_ms = int(chunk_end.timestamp() * 1000)

            try:
                raw = _fetch_klines(session, symbol, bybit_interval, start_ms, end_ms)
            except Exception as exc:
                log.error("  Failed chunk %s→%s: %s", chunk_start.date(), chunk_end.date(), exc)
                chunk_start = chunk_end
                continue

            if raw:
                rows = []
                for k in raw:
                    try:
                        ts_sec = int(k[0]) // 1000  # ms → s
                        rows.append((
                            symbol, "1m", "bybit", ts_sec,
                            float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]),
                        ))
                    except (ValueError, IndexError):
                        continue
                _bulk_insert(conn, rows)
                total_new += len(rows)

            chunk_secs = int((chunk_end - chunk_start).total_seconds())
            if pbar:
                pbar.update(chunk_secs)
            else:
                pct = min(100, total_new / max(1, total_days * 1440) * 100)
                log.info(
                    "  %s 1m  %5.1f%%  chunk %s→%s  +%d candles (total new: %s)",
                    symbol, pct,
                    chunk_start.strftime("%Y-%m-%d"),
                    chunk_end.strftime("%Y-%m-%d"),
                    len(raw), f"{total_new:,}",
                )

            chunk_start = chunk_end

    if pbar:
        pbar.close()

    return total_new


# ---------------------------------------------------------------------------
# Resample 1m → higher timeframes
# ---------------------------------------------------------------------------
def resample_and_save(
    conn: sqlite3.Connection,
    symbol: str,
    target_interval: str,
):
    """Read all 1m rows from DB, resample to target_interval, bulk insert."""
    rule = RESAMPLE_RULES.get(target_interval)
    if not rule:
        log.warning("  Unknown resample target: %s", target_interval)
        return

    # Read 1m data from DB into DataFrame
    rows = conn.execute(
        "SELECT timestamp, open, high, low, close, volume "
        "FROM market_data WHERE symbol=? AND interval='1m' ORDER BY timestamp",
        (symbol,),
    ).fetchall()

    if len(rows) < 10:
        log.warning("  Not enough 1m data for %s resample (%d rows)", target_interval, len(rows))
        return

    df = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df.index = pd.to_datetime(df["timestamp"], unit="s", utc=True)
    df = df.drop(columns=["timestamp"])

    resampled = df.resample(rule).agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
    }).dropna(how="all")

    if resampled.empty:
        return

    ts_out = (resampled.index.astype("int64") // 10**9).values
    insert_rows = [
        (symbol, target_interval, "bybit", int(ts_out[i]),
         float(resampled.iloc[i]["open"]),
         float(resampled.iloc[i]["high"]),
         float(resampled.iloc[i]["low"]),
         float(resampled.iloc[i]["close"]),
         float(resampled.iloc[i]["volume"]))
        for i in range(len(resampled))
    ]

    _bulk_insert(conn, insert_rows)
    log.info("  %s %s: %s candles (resampled from 1m)", symbol, target_interval, f"{len(insert_rows):,}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Populate CryptoQuant market data cache")
    parser.add_argument(
        "--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"],
        help="Symbols to download (default: BTCUSDT ETHUSDT)",
    )
    parser.add_argument(
        "--days", type=int, default=730,
        help="Days of history to download (default: 730 = 2 years)",
    )
    parser.add_argument(
        "--skip-resample", action="store_true",
        help="Only download 1m, skip resampling to higher timeframes",
    )
    args = parser.parse_args()

    log.info("=" * 60)
    log.info("CryptoQuant Cache Populator")
    log.info("  Symbols : %s", ", ".join(args.symbols))
    log.info("  Days    : %d (~%s candles per symbol @ 1m)",
             args.days, f"{args.days * 1440:,}")
    log.info("  DB      : %s", DB_PATH)
    log.info("  Resample: %s", "no" if args.skip_resample else "5m, 15m, 1h, 4h, 1d")
    log.info("=" * 60)

    # Ensure data directory exists
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")        # faster concurrent writes
    conn.execute("PRAGMA synchronous=NORMAL")       # good balance speed/safety
    conn.execute("PRAGMA cache_size=-64000")         # 64 MB page cache
    _ensure_table(conn)

    session = requests.Session()
    session.headers.update({"User-Agent": "QuantFactory/1.0"})

    for symbol in args.symbols:
        log.info("")
        log.info(">>> %s", symbol)
        t0 = time.time()

        new_candles = download_1m_chunked(conn, symbol, args.days, session)
        total_1m = _get_count(conn, symbol, "1m")
        elapsed = time.time() - t0
        log.info(
            "  %s 1m done: +%s new, %s total  (%.1f s)",
            symbol, f"{new_candles:,}", f"{total_1m:,}", elapsed,
        )

        if not args.skip_resample:
            log.info("  Resampling %s ...", symbol)
            for tf in ["5m", "15m", "1h", "4h", "1d"]:
                try:
                    resample_and_save(conn, symbol, tf)
                except Exception as exc:
                    log.error("  Resample %s failed: %s", tf, exc)

    conn.close()
    session.close()

    log.info("")
    log.info("All done!")


if __name__ == "__main__":
    main()
