"""
Central de dados: base em 5 minutos.

- Só baixamos candles de 5 min da Bybit (em chunks de 1000).
- Guardamos em SQLite (klines_base_5m).
- Outros timeframes (15m, 1h, 2h, 4h, 1d) são obtidos por resample da base 5m.
- Suporta 2 anos ou mais sem rebaixar; ideal para Evolution e testes de robustez.
"""
import asyncio
import logging
import time
from typing import Optional

import pandas as pd
import numpy as np
from sqlalchemy import select, delete, func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from backend.database.db import AsyncSessionLocal
from backend.database.models import KlinesBase5mModel, OpenInterestModel
from backend.core.execution.bybit_client import public_client

logger = logging.getLogger(__name__)

# 5m: 12 por hora * 24 = 288 candles por dia
CANDLES_5M_PER_DAY = 12 * 24
CHUNK_SIZE = 1000  # Bybit máx por request

# Minutos por timeframe (usado por engine.py e portfolio_engine.py)
TIMEFRAME_MINUTES = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "2h": 120,
    "4h": 240,
    "1d": 1440,
}


def _resample_rule(timeframe: str) -> str:
    """Regra pandas para resample (5m → timeframe)."""
    rules = {
        "5m": None,
        "15m": "15min",
        "30m": "30min",
        "1h": "1h",
        "2h": "2h",
        "4h": "4h",
        "1d": "1D",
    }
    return rules.get(timeframe)


async def download_base_5m(symbol: str, days: int, *, force_full: bool = False) -> dict:
    """
    Baixa candles de 5 min da Bybit em chunks e persiste na base.

    Modo incremental (default): só baixa o que falta antes do timestamp mais
    antigo já em cache. Se force_full=True, apaga tudo e rebaixa do zero.

    Returns:
        {"downloaded": int, "total_in_db": int, "candles_per_day": 288}
    """
    symbol = symbol.upper()
    target = days * CANDLES_5M_PER_DAY
    total_downloaded = 0

    # Verifica cache existente
    oldest_in_db: Optional[int] = None
    if not force_full:
        async with AsyncSessionLocal() as db:
            r = await db.execute(
                select(
                    func.count(KlinesBase5mModel.id),
                    func.min(KlinesBase5mModel.timestamp),
                ).where(KlinesBase5mModel.symbol == symbol)
            )
            row = r.one_or_none()
            count_in_db = (row[0] or 0) if row else 0
            oldest_in_db = (row[1]) if row and row[1] else None

        if count_in_db >= target:
            logger.info(f"[Central] {symbol} ja tem {count_in_db} candles (alvo {target}). Pulando download.")
            return {"downloaded": 0, "total_in_db": count_in_db, "candles_per_day": CANDLES_5M_PER_DAY}

        # Se temos dados, só precisamos baixar o que falta ANTES do oldest
        if oldest_in_db and count_in_db > 0:
            missing = target - count_in_db
            logger.info(f"[Central] {symbol}: {count_in_db} em cache, faltam ~{missing}. Download incremental.")
            end_ms = oldest_in_db - 1  # Começa antes do mais antigo
        else:
            end_ms = None
    else:
        # Full download: apaga tudo
        async with AsyncSessionLocal() as db:
            await db.execute(delete(KlinesBase5mModel).where(KlinesBase5mModel.symbol == symbol))
            await db.commit()
        end_ms = None

    while total_downloaded < target:
        df = await public_client.get_klines(
            symbol=symbol,
            interval="5m",
            limit=CHUNK_SIZE,
            end_ms=end_ms,
        )
        if df.empty or len(df) == 0:
            break

        # Persiste chunk (INSERT OR IGNORE via unique index ix_klines_sym_ts)
        async with AsyncSessionLocal() as db:
            values = []
            for _, row in df.iterrows():
                values.append({
                    "symbol": symbol,
                    "timestamp": int(row["timestamp"]),
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                })
            if values:
                # Bug ETH 2026-05-25: on_conflict_do_nothing(index_elements=) gerou
                # "ON CONFLICT clause does not match any PRIMARY KEY or UNIQUE
                # constraint" porque o schema declara `Index(..., unique=True)` e
                # não UniqueConstraint, então o dialeto aiosqlite não casa o índice.
                # Fix defensivo: SQLite nativo `INSERT OR IGNORE` (prefix_with)
                # ignora qualquer constraint violation — semântica idêntica pro
                # nosso uso (deduplicar por symbol+timestamp).
                stmt = sqlite_insert(KlinesBase5mModel).values(values).prefix_with("OR IGNORE")
                try:
                    await db.execute(stmt)
                    await db.commit()
                except Exception as e:
                    # Retry single-row se bulk falhar (race extrema)
                    logger.warning(f"[Central] bulk INSERT 5m falhou ({type(e).__name__}: {e}); fallback row-by-row")
                    await db.rollback()
                    for v in values:
                        try:
                            await db.execute(sqlite_insert(KlinesBase5mModel).values(v).prefix_with("OR IGNORE"))
                        except Exception:
                            continue
                    await db.commit()

        total_downloaded += len(df)
        oldest = int(df["timestamp"].min())
        end_ms = oldest - 1
        logger.info(f"[Central] {symbol} 5m: +{len(df)} (total baixado {total_downloaded})")
        await asyncio.sleep(0.2)  # evita rate limit (non-blocking)

        # Se modo incremental, parar quando atingir o alvo
        if not force_full and oldest_in_db:
            async with AsyncSessionLocal() as db:
                r = await db.execute(
                    select(func.count(KlinesBase5mModel.id)).where(
                        KlinesBase5mModel.symbol == symbol
                    )
                )
                current_total = r.scalar() or 0
            if current_total >= target:
                break

    # Conta total final no DB
    async with AsyncSessionLocal() as db:
        r = await db.execute(
            select(func.count(KlinesBase5mModel.id)).where(
                KlinesBase5mModel.symbol == symbol
            )
        )
        total_in_db = r.scalar() or 0

    return {
        "downloaded": total_downloaded,
        "total_in_db": total_in_db,
        "candles_per_day": CANDLES_5M_PER_DAY,
    }


async def _insert_5m_rows(symbol: str, df: pd.DataFrame) -> int:
    """Persiste um chunk de candles 5m com INSERT OR IGNORE. Retorna nº de linhas enviadas."""
    if df is None or df.empty:
        return 0
    values = [
        {
            "symbol": symbol,
            "timestamp": int(row["timestamp"]),
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row["volume"]),
        }
        for _, row in df.iterrows()
    ]
    async with AsyncSessionLocal() as db:
        stmt = sqlite_insert(KlinesBase5mModel).values(values).prefix_with("OR IGNORE")
        try:
            await db.execute(stmt)
            await db.commit()
        except Exception as e:
            logger.warning(f"[Central] bulk INSERT 5m falhou ({type(e).__name__}: {e}); fallback row-by-row")
            await db.rollback()
            for v in values:
                try:
                    await db.execute(sqlite_insert(KlinesBase5mModel).values(v).prefix_with("OR IGNORE"))
                except Exception:
                    continue
            await db.commit()
    return len(values)


async def backfill_recent_5m(symbol: str, *, max_chunks: int = 400) -> dict:
    """
    Preenche o gap entre o candle mais RECENTE em cache e agora.

    `download_base_5m` só caminha para trás (a partir do candle mais antigo),
    então um sistema parado por meses nunca recupera o presente — foi o que
    aconteceu entre 2026-02 e 2026-09. Esta função caminha para trás a partir
    de agora e para ao alcançar o que já existe.
    """
    symbol = symbol.upper()

    async with AsyncSessionLocal() as db:
        r = await db.execute(
            select(func.max(KlinesBase5mModel.timestamp)).where(
                KlinesBase5mModel.symbol == symbol
            )
        )
        newest_in_db: Optional[int] = r.scalar()

    inserted = 0
    end_ms: Optional[int] = None
    for _ in range(max_chunks):
        df = await public_client.get_klines(
            symbol=symbol, interval="5m", limit=CHUNK_SIZE, end_ms=end_ms
        )
        if df is None or df.empty:
            break
        inserted += await _insert_5m_rows(symbol, df)
        oldest = int(df["timestamp"].min())
        # Alcançamos o cache existente → gap fechado.
        if newest_in_db is not None and oldest <= newest_in_db:
            break
        end_ms = oldest - 1
        await asyncio.sleep(0.2)  # rate limit

    async with AsyncSessionLocal() as db:
        r = await db.execute(
            select(
                func.count(KlinesBase5mModel.id),
                func.min(KlinesBase5mModel.timestamp),
                func.max(KlinesBase5mModel.timestamp),
            ).where(KlinesBase5mModel.symbol == symbol)
        )
        row = r.one()

    return {
        "symbol": symbol,
        "rows_sent": inserted,
        "total_in_db": row[0] or 0,
        "oldest_ms": row[1],
        "newest_ms": row[2],
    }


async def get_base_5m(
    symbol: str, days: int, *, end_ms: Optional[int] = None
) -> pd.DataFrame:
    """
    Lê da base 5m (últimos N dias). Retorna vazio se não houver dados suficientes.

    `end_ms` limita a leitura a candles com timestamp <= end_ms. É o mecanismo
    que mantém o holdout fora do alcance da evolução (ver backend/config/holdout.py).
    """
    symbol = symbol.upper()
    limit = days * CANDLES_5M_PER_DAY

    async with AsyncSessionLocal() as db:
        q = select(KlinesBase5mModel).where(KlinesBase5mModel.symbol == symbol)
        if end_ms is not None:
            q = q.where(KlinesBase5mModel.timestamp <= int(end_ms))
        result = await db.execute(
            q.order_by(KlinesBase5mModel.timestamp.desc()).limit(limit)
        )
        rows = result.scalars().all()

    if len(rows) < min(limit, 200):
        return pd.DataFrame()

    rows_sorted = sorted(rows, key=lambda r: r.timestamp)
    df = pd.DataFrame(
        [
            {
                "timestamp": r.timestamp,
                "open": r.open,
                "high": r.high,
                "low": r.low,
                "close": r.close,
                "volume": r.volume,
            }
            for r in rows_sorted
        ]
    )
    df["datetime"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df.set_index("datetime", inplace=True)
    return df


def resample_5m_to(df_5m: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    """Resample OHLCV de 5m para o timeframe pedido."""
    if timeframe == "5m" or df_5m.empty:
        return df_5m.copy()

    rule = _resample_rule(timeframe)
    if not rule:
        return df_5m.copy()

    resampled = df_5m.resample(rule).agg(
        {
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        }
    ).dropna()
    resampled["timestamp"] = (resampled.index.astype("int64") // 10**6).astype(int)
    # Mantém mesmo formato que Bybit: index datetime + coluna timestamp
    return resampled


async def get_klines_central(
    symbol: str,
    timeframe: str,
    days: int,
    *,
    ensure_download: bool = True,
    include_holdout: bool = False,
) -> pd.DataFrame:
    """
    Obtém klines da central: base 5m + resample se necessário.

    Se ensure_download=True e não houver dados suficientes na base, baixa primeiro.

    `include_holdout=False` (default) corta a leitura na fronteira do holdout
    (backend/config/holdout.py). TODO caminho de evolução, fitness e validação
    usa o default. Só a avaliação final passa include_holdout=True — uma vez.
    """
    symbol = symbol.upper()
    cutoff_ms: Optional[int] = None
    if not include_holdout:
        from backend.config.holdout import train_end_ms, holdout_unlocked

        if not holdout_unlocked():
            cutoff_ms = train_end_ms()

    if ensure_download:
        async with AsyncSessionLocal() as db:
            r = await db.execute(
                select(func.count(KlinesBase5mModel.id)).where(
                    KlinesBase5mModel.symbol == symbol
                )
            )
            count = r.scalar() or 0
        needed = days * CANDLES_5M_PER_DAY
        # Tolerância de 90%: se já temos 90%+ dos candles, não rebaixa
        if count < int(needed * 0.9):
            await download_base_5m(symbol, days)

    df_5m = await get_base_5m(symbol, days, end_ms=cutoff_ms)
    if df_5m.empty:
        return df_5m

    if timeframe == "5m":
        return df_5m

    df = resample_5m_to(df_5m, timeframe)
    if df.empty:
        return df_5m
    return df


async def central_status(symbol: str) -> dict:
    """Retorna quantos candles 5m temos na base para o símbolo."""
    symbol = symbol.upper()
    try:
        async with AsyncSessionLocal() as db:
            r = await db.execute(
                select(
                    func.count(KlinesBase5mModel.id).label("count"),
                    func.min(KlinesBase5mModel.timestamp).label("oldest_ms"),
                    func.max(KlinesBase5mModel.timestamp).label("newest_ms"),
                ).where(KlinesBase5mModel.symbol == symbol)
            )
            row = r.one_or_none()
    except Exception as e:
        logger.debug(f"central_status falhou (tabela pode não existir ainda): {e}")
        return {"symbol": symbol, "total_candles_5m": 0, "days_approx": 0}
    if not row or row.count == 0:
        return {"symbol": symbol, "total_candles_5m": 0, "days_approx": 0}
    days_approx = row.count / CANDLES_5M_PER_DAY
    return {
        "symbol": symbol,
        "total_candles_5m": row.count,
        "days_approx": round(days_approx, 1),
        "oldest_ms": row.oldest_ms,
        "newest_ms": row.newest_ms,
    }


async def clear_klines_central(symbol: str) -> bool:
    """Remove todos os candles 5m do símbolo da central."""
    symbol = symbol.upper()
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(KlinesBase5mModel).where(KlinesBase5mModel.symbol == symbol)
            )
            await db.commit()
        logger.info(f"[Central] Cache limpo para {symbol}")
        return True
    except Exception as e:
        logger.error(f"[Central] Erro ao limpar cache de {symbol}: {e}")
        return False


# ─── Open Interest ────────────────────────────────────────────────────────

OI_CHUNK_SIZE = 200  # Bybit max por request para OI


async def download_oi_5m(symbol: str, days: int) -> dict:
    """
    Baixa Open Interest histórico em intervalos de 5m da Bybit.

    Paginação backward via endTime. Armazena em OpenInterestModel (dedup por timestamp).

    Returns:
        {"downloaded": int, "total_in_db": int}
    """
    symbol = symbol.upper()
    target = days * CANDLES_5M_PER_DAY
    total_downloaded = 0

    # Verifica cache existente
    async with AsyncSessionLocal() as db:
        r = await db.execute(
            select(
                func.count(OpenInterestModel.id),
                func.min(OpenInterestModel.timestamp),
            ).where(OpenInterestModel.symbol == symbol)
        )
        row = r.one_or_none()
        count_in_db = (row[0] or 0) if row else 0
        oldest_in_db = (row[1]) if row and row[1] else None

    if count_in_db >= target:
        logger.info(f"[Central OI] {symbol} ja tem {count_in_db} registros OI (alvo {target}). Pulando.")
        return {"downloaded": 0, "total_in_db": count_in_db}

    # Download incremental: começa antes do mais antigo em cache
    end_ms = (oldest_in_db - 1) if oldest_in_db and count_in_db > 0 else None

    while total_downloaded < target:
        records = await public_client.get_open_interest_historical(
            symbol, interval="5m", end_ms=end_ms, limit=OI_CHUNK_SIZE
        )
        if not records:
            break

        # Persiste com INSERT OR IGNORE (via unique index ix_oi_sym_ts)
        async with AsyncSessionLocal() as db:
            values = []
            for rec in records:
                ts = int(rec.get("timestamp", 0))
                oi_val = float(rec.get("openInterest", 0))
                if ts == 0 or oi_val == 0:
                    continue
                values.append({
                    "symbol": symbol, "timestamp": ts, "open_interest": oi_val
                })
            inserted = len(values)
            if values:
                # Mesmo fix do bug ETH 5m (linha ~126): usar OR IGNORE nativo
                # do SQLite ao invés de on_conflict_do_nothing(index_elements=).
                stmt = sqlite_insert(OpenInterestModel).values(values).prefix_with("OR IGNORE")
                try:
                    await db.execute(stmt)
                    await db.commit()
                except Exception as e:
                    logger.warning(f"[Central OI] bulk INSERT falhou ({type(e).__name__}: {e}); fallback row-by-row")
                    await db.rollback()
                    for v in values:
                        try:
                            await db.execute(sqlite_insert(OpenInterestModel).values(v).prefix_with("OR IGNORE"))
                        except Exception:
                            continue
                    await db.commit()

        total_downloaded += len(records)
        # Próxima página: antes do timestamp mais antigo desta batch
        oldest_ts = min(int(r.get("timestamp", 0)) for r in records if r.get("timestamp"))
        end_ms = oldest_ts - 1
        logger.info(f"[Central OI] {symbol}: +{inserted} novos (batch {len(records)}, total baixado {total_downloaded})")
        await asyncio.sleep(0.25)  # rate limit (non-blocking)

        # Verifica progresso incremental
        if oldest_in_db and count_in_db > 0:
            async with AsyncSessionLocal() as db:
                r = await db.execute(
                    select(func.count(OpenInterestModel.id)).where(
                        OpenInterestModel.symbol == symbol
                    )
                )
                current_total = r.scalar() or 0
            if current_total >= target:
                break

    # Total final
    async with AsyncSessionLocal() as db:
        r = await db.execute(
            select(func.count(OpenInterestModel.id)).where(
                OpenInterestModel.symbol == symbol
            )
        )
        total_in_db = r.scalar() or 0

    return {"downloaded": total_downloaded, "total_in_db": total_in_db}


async def get_oi_series(symbol: str, days: int) -> Optional[np.ndarray]:
    """
    Retorna OI como numpy array alinhado por timestamp crescente.

    Retorna None se não houver dados OI suficientes (< 100 registros).
    O array é indexado por posição, não por timestamp — o caller deve
    alinhar com o DataFrame OHLCV via merge por timestamp.
    """
    symbol = symbol.upper()
    limit = days * CANDLES_5M_PER_DAY

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(OpenInterestModel.timestamp, OpenInterestModel.open_interest)
            .where(OpenInterestModel.symbol == symbol)
            .order_by(OpenInterestModel.timestamp.desc())
            .limit(limit)
        )
        rows = result.all()

    if len(rows) < 100:
        return None

    # Ordena crescente (mais antigo primeiro)
    rows_sorted = sorted(rows, key=lambda r: r[0])
    return np.array([r[1] for r in rows_sorted], dtype=float)


async def get_oi_aligned(symbol: str, df_ohlcv: pd.DataFrame) -> Optional[np.ndarray]:
    """
    Retorna OI alinhado com o DataFrame OHLCV (merge por timestamp).

    Se OI não disponível, retorna None.
    Valores sem correspondência são preenchidos via forward-fill.
    """
    symbol = symbol.upper()

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(OpenInterestModel.timestamp, OpenInterestModel.open_interest)
            .where(OpenInterestModel.symbol == symbol)
            .order_by(OpenInterestModel.timestamp.asc())
        )
        rows = result.all()

    if len(rows) < 100:
        return None

    oi_df = pd.DataFrame(rows, columns=["timestamp", "open_interest"])

    # Merge com timestamps do OHLCV
    if "timestamp" not in df_ohlcv.columns:
        return None

    merged = pd.merge(
        df_ohlcv[["timestamp"]].reset_index(drop=True),
        oi_df,
        on="timestamp",
        how="left",
    )
    # Forward-fill gaps com limite (M5: OI pode mudar durante gaps grandes)
    # Limita ffill a 12 períodos (1 hora em 5m) — gaps maiores viram 0.0
    merged["open_interest"] = merged["open_interest"].ffill(limit=12).bfill(limit=12).fillna(0.0)

    return merged["open_interest"].values


async def _resolve_category(symbol: str) -> str:
    """
    Determina a categoria Bybit para o símbolo.

    Retorna 'linear' para contratos perpétuos USDT,
    'inverse' para contratos inversos, 'spot' para spot.
    """
    s = symbol.upper()
    if s.endswith("USDT") or s.endswith("USDC"):
        return "linear"
    if s.endswith("USD"):
        return "inverse"
    return "spot"
