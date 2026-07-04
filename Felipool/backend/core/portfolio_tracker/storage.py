"""Persistência SQLite para snapshots históricos do portfolio."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Iterator, Optional

from core.portfolio_tracker.base import PositionState

logger = logging.getLogger(__name__)


def _default_db_path() -> Path:
    """DB fora do OneDrive — SQLite + sync de arquivo em uso corrompe.

    %LOCALAPPDATA%\\Felipool\\portfolio_tracker.db no Windows; ~/.felipool
    como fallback em outros SOs.
    """
    local = os.getenv("LOCALAPPDATA", "").strip()
    base = Path(local) / "Felipool" if local else Path.home() / ".felipool"
    return base / "portfolio_tracker.db"


DEFAULT_DB_PATH = _default_db_path()


def _db_path() -> Path:
    env = os.getenv("PORTFOLIO_TRACKER_DB", "").strip()
    return Path(env) if env else DEFAULT_DB_PATH


@contextmanager
def get_conn(db_path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    p = db_path or _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        pass
    try:
        yield conn
    finally:
        conn.close()


def init_schema(db_path: Optional[Path] = None) -> None:
    with get_conn(db_path) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            wallet TEXT NOT NULL,
            position_id TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            current_value_usd REAL NOT NULL,
            principal_usd REAL NOT NULL,
            unrealized_pnl_usd REAL NOT NULL,
            unrealized_pnl_pct REAL NOT NULL,
            apy_current REAL NOT NULL,
            status TEXT NOT NULL,
            raw_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_snap_wallet_ts ON snapshots(wallet, timestamp DESC);
        CREATE INDEX IF NOT EXISTS idx_snap_pos_ts ON snapshots(position_id, timestamp DESC);

        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            wallet TEXT NOT NULL,
            position_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            triggered_at TEXT NOT NULL,
            details_json TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_alerts_wallet_ts ON alerts(wallet, triggered_at DESC);
        """)
        c.commit()


def save_snapshot(
    wallet: str, states: list[PositionState],
    db_path: Optional[Path] = None,
    timestamp: Optional[str] = None,
) -> int:
    """Insere uma linha por position no snapshot. Retorna count.

    O timestamp da linha é o do CICLO (agora), não o last_updated do state —
    garante que todas as linhas de um ciclo caem no mesmo bucket temporal.
    """
    init_schema(db_path)
    ts = timestamp or datetime.now(timezone.utc).isoformat()
    rows = [(
        wallet, s.position_id, ts,
        s.current_value_usd, s.principal_usd,
        s.unrealized_pnl_usd, s.unrealized_pnl_pct,
        s.apy_current, s.status,
        json.dumps(s.to_dict(), default=str),
    ) for s in states]
    with get_conn(db_path) as c:
        c.executemany(
            "INSERT INTO snapshots(wallet,position_id,timestamp,current_value_usd,"
            "principal_usd,unrealized_pnl_usd,unrealized_pnl_pct,apy_current,status,raw_json) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
        c.commit()
    return len(rows)


def get_latest_per_position(wallet: str, db_path: Optional[Path] = None) -> dict[str, dict]:
    """Retorna {position_id: latest_row}."""
    init_schema(db_path)
    with get_conn(db_path) as c:
        cur = c.execute(
            "SELECT s.* FROM snapshots s "
            "WHERE s.id = ("
            "  SELECT MAX(id) FROM snapshots WHERE position_id = s.position_id AND wallet = ?"
            ") AND s.wallet = ?",
            (wallet, wallet),
        )
        return {row["position_id"]: dict(row) for row in cur.fetchall()}


def get_equity_history(
    wallet: str, period_days: int = 30, db_path: Optional[Path] = None,
) -> list[dict]:
    """Retorna timeline agregada wallet por hora.

    Resultado: [{timestamp, total_current_value, total_pnl_usd, total_pnl_pct}, ...].

    Por (posição, hora) usamos APENAS a última linha — snapshots repetidos na
    mesma hora (scheduler + botão manual) não podem somar $2000 num portfolio
    de $1000.

    Linhas unknown (falha de leitura) usam CARRY-FORWARD do último valor
    conhecido da posição — nem soma $0 (mergulho falso do tamanho da posição)
    nem simplesmente some da soma. Posição que nunca teve leitura fica fora.
    """
    init_schema(db_path)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=period_days)).isoformat()
    with get_conn(db_path) as c:
        cur = c.execute(
            "SELECT substr(timestamp,1,13) AS hour, position_id, status, "
            "current_value_usd, principal_usd "
            "FROM snapshots WHERE id IN ("
            "  SELECT MAX(id) FROM snapshots "
            "  WHERE wallet = ? AND timestamp >= ? "
            "  GROUP BY substr(timestamp,1,13), position_id"
            ") ORDER BY hour ASC",
            (wallet, cutoff),
        )
        rows = cur.fetchall()

    # agrupa por hora preservando ordem cronológica
    by_hour: dict[str, list] = {}
    for r in rows:
        by_hour.setdefault(r["hour"], []).append(r)

    last_known: dict[str, tuple[float, float]] = {}  # pos_id -> (value, principal)
    out = []
    for hour in sorted(by_hour):
        value = 0.0
        principal = 0.0
        for r in by_hour[hour]:
            pid = r["position_id"]
            if r["status"] != "unknown":
                last_known[pid] = (r["current_value_usd"] or 0.0, r["principal_usd"] or 0.0)
            if pid in last_known:
                v, p = last_known[pid]
                value += v
                principal += p
        if principal <= 0 and value <= 0:
            continue  # hora só com posições que nunca tiveram leitura
        pnl = value - principal
        pnl_pct = (pnl / principal * 100) if principal > 0 else 0.0
        out.append({
            "timestamp": hour + ":00:00+00:00",
            "total_current_value_usd": round(value, 4),
            "total_principal_usd": round(principal, 4),
            "total_pnl_usd": round(pnl, 4),
            "total_pnl_pct": round(pnl_pct, 4),
        })
    return out


def save_alert(
    wallet: str, position_id: str, kind: str, severity: str, message: str,
    details: Optional[dict] = None, db_path: Optional[Path] = None,
) -> None:
    init_schema(db_path)
    with get_conn(db_path) as c:
        c.execute(
            "INSERT INTO alerts(wallet,position_id,kind,severity,message,triggered_at,details_json) "
            "VALUES (?,?,?,?,?,?,?)",
            (wallet, position_id, kind, severity, message,
             datetime.now(timezone.utc).isoformat(),
             json.dumps(details or {}, default=str)),
        )
        c.commit()


def get_recent_alerts(
    wallet: str, hours: int = 24, db_path: Optional[Path] = None,
) -> list[dict]:
    init_schema(db_path)
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    with get_conn(db_path) as c:
        cur = c.execute(
            "SELECT * FROM alerts WHERE wallet = ? AND triggered_at >= ? "
            "ORDER BY triggered_at DESC LIMIT 50",
            (wallet, cutoff),
        )
        return [dict(r) for r in cur.fetchall()]


def has_recent_alert(
    wallet: str, position_id: str, kind: str, hours: int = 24,
    db_path: Optional[Path] = None,
) -> bool:
    """Dedup: já existe alerta igual (wallet, position, kind) na janela?"""
    init_schema(db_path)
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    with get_conn(db_path) as c:
        cur = c.execute(
            "SELECT 1 FROM alerts WHERE wallet = ? AND position_id = ? "
            "AND kind = ? AND triggered_at >= ? LIMIT 1",
            (wallet, position_id, kind, cutoff),
        )
        return cur.fetchone() is not None


def purge_old_snapshots(
    retention_days: int = 90, db_path: Optional[Path] = None,
) -> int:
    """Remove snapshots e alertas mais velhos que retention_days.

    A equity curve usa 365d no máximo se você quiser; default 90d cobre o
    uso real (30d de curva + janela 24h de alertas) sem crescimento infinito.
    """
    init_schema(db_path)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
    with get_conn(db_path) as c:
        cur = c.execute("DELETE FROM snapshots WHERE timestamp < ?", (cutoff,))
        n = cur.rowcount
        c.execute("DELETE FROM alerts WHERE triggered_at < ?", (cutoff,))
        c.commit()
    if n:
        logger.info(f"purge_old_snapshots: {n} snapshots removidos (<{cutoff[:10]})")
    return n
