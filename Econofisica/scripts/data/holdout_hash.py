"""Reproduz os sha256 registrados em HOLDOUT_LOCK.md."""
import hashlib, sqlite3, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.config.holdout import TRAIN_END_MS  # noqa: E402

SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT"]

if __name__ == "__main__":
    c = sqlite3.connect(str(ROOT / "econofisica.db"))
    for s in sys.argv[1:] or SYMBOLS:
        h = hashlib.sha256()
        n = 0
        for t, o, hi, lo, cl, v in c.execute(
            "select timestamp,open,high,low,close,volume from klines_base_5m "
            "where symbol=? and timestamp>? order by timestamp", (s, TRAIN_END_MS)
        ):
            h.update(f"{t}|{o:.8f}|{hi:.8f}|{lo:.8f}|{cl:.8f}|{v:.8f}".encode())
            n += 1
        print(f"{s:10s} n={n:7d} sha256={h.hexdigest()}")
