"""
Market Data Cache System
Gerencia download, armazenamento e validação de dados históricos.
Suporta base 1m: baixe 1m e construa 5m, 15m, 1h, 4h, 1d por resample.
"""

import logging
from datetime import datetime, timedelta
from typing import Tuple, List, Optional, Dict
import numpy as np
import pandas as pd
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from .models import MarketData
from .database import SessionLocal

logger = logging.getLogger(__name__)

# Mapeamento intervalo -> regra pandas para resample
RESAMPLE_RULES = {
    "1m": "1min",
    "5m": "5min",
    "15m": "15min",
    "1h": "1h",
    "4h": "4h",
    "1d": "1D",
}


def resample_ohlcv(
    data: Dict[str, np.ndarray],
    timestamps: np.ndarray,
    to_interval: str,
) -> Tuple[Dict[str, np.ndarray], np.ndarray]:
    """
    Agrega OHLCV de 1m para um timeframe maior (5m, 15m, 1h, 4h, 1d).
    open=first, high=max, low=min, close=last, volume=sum.

    Returns:
        (data_dict, timestamps_array)
    """
    rule = RESAMPLE_RULES.get(to_interval)
    if not rule:
        raise ValueError(f"Intervalo não suportado para resample: {to_interval}")

    df = pd.DataFrame({
        "open": data["open"],
        "high": data["high"],
        "low": data["low"],
        "close": data["close"],
        "volume": data["volume"],
    }, index=pd.to_datetime(timestamps, unit="s"))
    df.index.name = "timestamp"

    resampled = df.resample(rule).agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
    }).dropna(how="all")

    if len(resampled) == 0:
        raise ValueError(f"Resample para {to_interval} gerou 0 candles")

    ts_out = resampled.index.astype("int64") // 10**9
    return (
        {
            "open": resampled["open"].values,
            "high": resampled["high"].values,
            "low": resampled["low"].values,
            "close": resampled["close"].values,
            "volume": resampled["volume"].values,
        },
        ts_out.values,
    )


class DataQualityError(Exception):
    """Erro de qualidade de dados (gaps, inconsistências)"""
    pass


async def validate_data_quality(
    timestamps: List[int],
    interval: str,
    symbol: str
) -> Tuple[bool, List[str]]:
    """
    Valida qualidade dos dados históricos

    Returns:
        (is_valid, issues_list)
    """
    issues = []

    if len(timestamps) < 2:
        issues.append("Dados insuficientes (< 2 candles)")
        return False, issues

    # Determina intervalo esperado em segundos
    interval_seconds = {
        "1m": 60,
        "5m": 300,
        "15m": 900,
        "1h": 3600,
        "4h": 14400,
        "1d": 86400,
    }.get(interval)

    if not interval_seconds:
        issues.append(f"Intervalo desconhecido: {interval}")
        return False, issues

    # Verifica gaps (diferença maior que 2x o intervalo = gap)
    timestamps_sorted = sorted(timestamps)
    max_allowed_gap = interval_seconds * 2

    gaps_found = []
    for i in range(1, len(timestamps_sorted)):
        diff = timestamps_sorted[i] - timestamps_sorted[i-1]
        if diff > max_allowed_gap:
            gap_hours = diff / 3600
            gaps_found.append(f"Gap de {gap_hours:.1f}h entre {datetime.fromtimestamp(timestamps_sorted[i-1])} e {datetime.fromtimestamp(timestamps_sorted[i])}")

    if gaps_found:
        for gap in gaps_found[:5]:  # Mostra primeiros 5 gaps
            issues.append(gap)
        if len(gaps_found) > 5:
            issues.append(f"... e mais {len(gaps_found) - 5} gaps")

    # Verifica duplicatas
    unique_timestamps = len(set(timestamps))
    if unique_timestamps < len(timestamps):
        issues.append(f"Duplicatas encontradas: {len(timestamps) - unique_timestamps} candles")

    is_valid = len(issues) == 0

    if not is_valid:
        logger.warning(f"[QualityCheck] {symbol} {interval}: {len(issues)} problemas encontrados")

    return is_valid, issues


async def cache_market_data(
    symbol: str,
    interval: str,
    candles: List[dict],
    exchange: str = "bybit"
) -> int:
    """
    Armazena candles no cache (database)

    Returns:
        Número de candles salvos
    """
    if not candles:
        return 0

    async with SessionLocal() as db:
        saved_count = 0

        for candle in candles:
            # Cria objeto MarketData
            market_data = MarketData(
                symbol=symbol,
                interval=interval,
                exchange=exchange,
                timestamp=int(candle["timestamp"]),
                open=float(candle["open"]),
                high=float(candle["high"]),
                low=float(candle["low"]),
                close=float(candle["close"]),
                volume=float(candle["volume"]),
            )

            # Usa merge para evitar duplicatas (upsert)
            db.add(market_data)
            saved_count += 1

        try:
            await db.commit()
            logger.info(f"[Cache] Salvos {saved_count} candles de {symbol} {interval}")
        except Exception as e:
            await db.rollback()
            # Se erro de constraint (duplicata), ignora
            if "UNIQUE constraint" in str(e):
                logger.debug(f"[Cache] Alguns candles já existiam (ignorado)")
            else:
                logger.error(f"[Cache] Erro ao salvar: {e}")
                raise

    return saved_count


async def get_cached_data(
    symbol: str,
    interval: str,
    start_timestamp: int,
    end_timestamp: int,
    validate: bool = True
) -> Tuple[Optional[np.ndarray], Optional[np.ndarray], Optional[np.ndarray], List[str]]:
    """
    Busca dados do cache

    Returns:
        (data_array, prices_array, timestamps_array, issues_list)
        Se não houver dados suficientes, retorna (None, None, None, issues)
    """
    async with SessionLocal() as db:
        # Query para buscar candles
        stmt = select(MarketData).where(
            and_(
                MarketData.symbol == symbol,
                MarketData.interval == interval,
                MarketData.timestamp >= start_timestamp,
                MarketData.timestamp <= end_timestamp
            )
        ).order_by(MarketData.timestamp)

        result = await db.execute(stmt)
        candles = result.scalars().all()

        if not candles:
            return None, None, None, ["Nenhum dado encontrado no cache"]

        logger.info(f"[Cache] Encontrados {len(candles)} candles de {symbol} {interval}")

        # Converte para arrays
        timestamps = [c.timestamp for c in candles]
        opens = [c.open for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        closes = [c.close for c in candles]
        volumes = [c.volume for c in candles]

        # Valida qualidade
        issues = []
        if validate:
            is_valid, issues = await validate_data_quality(timestamps, interval, symbol)
            if not is_valid:
                logger.warning(f"[Cache] Dados com problemas: {issues}")

        # Monta arrays no formato esperado pela evolution
        data = np.column_stack([opens, highs, lows, closes, volumes])
        prices = np.array(closes)
        timestamps_array = np.array(timestamps)

        return data, prices, timestamps_array, issues


async def download_and_cache_historical_data(
    symbol: str,
    interval: str = "1h",
    days: int = 1460,  # 4 anos
    exchange: str = "bybit",
    force_update: bool = False
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, List[str]]:
    """
    Download de dados históricos e cache
    Se já existir no cache e não for force_update, retorna do cache

    Returns:
        (data, prices, timestamps, issues)
    """
    end_time = datetime.now()
    start_time = end_time - timedelta(days=days)

    start_ts = int(start_time.timestamp())
    end_ts = int(end_time.timestamp())

    # Tenta buscar do cache primeiro
    if not force_update:
        logger.info(f"[Cache] Buscando {symbol} {interval} do cache...")
        data, prices, timestamps, issues = await get_cached_data(
            symbol, interval, start_ts, end_ts, validate=True
        )

        if data is not None:
            logger.info(f"[Cache] Usando dados do cache ({len(timestamps)} candles)")
            return data, prices, timestamps, issues

    # Se não tem no cache, faz download
    logger.info(f"[Download] Baixando {days} dias de {symbol} {interval}...")

    from CryptoQuant.data_engine import BybitDataFetcher

    fetcher = BybitDataFetcher()
    data, prices, timestamps = fetcher.fetch_data_for_mining(
        symbol=symbol,
        interval=interval,
        days=days
    )

    # Valida qualidade dos dados baixados
    timestamps_list = timestamps.tolist() if hasattr(timestamps, 'tolist') else list(timestamps)
    is_valid, issues = await validate_data_quality(timestamps_list, interval, symbol)

    if issues:
        logger.warning(f"[Download] Problemas encontrados: {issues}")

    # Salva no cache para próximas vezes
    candles_dict = []

    # Handle both dict and 2D array formats
    if isinstance(data, dict):
        # Data is a dict with keys: open, high, low, close, volume
        for i in range(len(timestamps)):
            candles_dict.append({
                "timestamp": int(timestamps[i]),
                "open": float(data["open"][i]),
                "high": float(data["high"][i]),
                "low": float(data["low"][i]),
                "close": float(data["close"][i]),
                "volume": float(data["volume"][i]),
            })
    else:
        # Data is a 2D numpy array
        for i in range(len(timestamps)):
            candles_dict.append({
                "timestamp": int(timestamps[i]),
                "open": float(data[i][0]),
                "high": float(data[i][1]),
                "low": float(data[i][2]),
                "close": float(data[i][3]),
                "volume": float(data[i][4]),
            })

    saved = await cache_market_data(symbol, interval, candles_dict, exchange)
    logger.info(f"[Cache] Salvos {saved} candles no database")

    return data, prices, timestamps, issues


async def download_1m_and_build_timeframes(
    symbol: str,
    days: int = 1460,
    exchange: str = "bybit",
    force_update: bool = False,
) -> Dict:
    """
    Baixa dados em 1m e constrói 5m, 15m, 1h, 4h, 1d por resample.
    Uma única fonte (1m) garante consistência entre timeframes.

    Returns:
        Dict com summary: { "1m": candle_count, "5m": ..., "issues": [...] }
    """
    from CryptoQuant.data_engine import BybitDataFetcher

    logger.info(f"[Cache] Download 1m + build timeframes: {symbol} ({days} dias)")

    fetcher = BybitDataFetcher()
    data_1m, prices_1m, timestamps_1m = fetcher.fetch_data_for_mining(
        symbol=symbol,
        interval="1m",
        days=days,
    )

    if data_1m is None or len(timestamps_1m) < 100:
        return {"error": "Dados 1m insuficientes", "symbol": symbol}

    timestamps_list = timestamps_1m.tolist() if hasattr(timestamps_1m, "tolist") else list(timestamps_1m)
    is_valid, issues = await validate_data_quality(timestamps_list, "1m", symbol)
    if issues:
        logger.warning(f"[Cache] Problemas 1m: {issues}")

    summary = {}
    # Salva 1m
    candles_1m = []
    n = len(timestamps_1m)
    if isinstance(data_1m, dict):
        for i in range(n):
            candles_1m.append({
                "timestamp": int(timestamps_1m[i]),
                "open": float(data_1m["open"][i]),
                "high": float(data_1m["high"][i]),
                "low": float(data_1m["low"][i]),
                "close": float(data_1m["close"][i]),
                "volume": float(data_1m["volume"][i]),
            })
    else:
        for i in range(n):
            candles_1m.append({
                "timestamp": int(timestamps_1m[i]),
                "open": float(data_1m[i][0]),
                "high": float(data_1m[i][1]),
                "low": float(data_1m[i][2]),
                "close": float(data_1m[i][3]),
                "volume": float(data_1m[i][4]),
            })
    saved_1m = await cache_market_data(symbol, "1m", candles_1m, exchange)
    summary["1m"] = saved_1m

    # Resample e salva os demais
    for interval in ["5m", "15m", "1h", "4h", "1d"]:
        try:
            data_tf, ts_tf = resample_ohlcv(data_1m, timestamps_1m, interval)
            candles_tf = []
            for i in range(len(ts_tf)):
                candles_tf.append({
                    "timestamp": int(ts_tf[i]),
                    "open": float(data_tf["open"][i]),
                    "high": float(data_tf["high"][i]),
                    "low": float(data_tf["low"][i]),
                    "close": float(data_tf["close"][i]),
                    "volume": float(data_tf["volume"][i]),
                })
            saved_tf = await cache_market_data(symbol, interval, candles_tf, exchange)
            summary[interval] = saved_tf
            logger.info(f"[Cache] {interval}: {saved_tf} candles (resample)")
        except Exception as e:
            logger.warning(f"[Cache] Resample {interval} falhou: {e}")
            summary[interval] = 0

    summary["issues"] = issues if issues else []
    return summary


async def prepopulate_cache(symbols: List[str] = None, days: int = 1460):
    """
    Pré-popula cache com principais moedas
    """
    if symbols is None:
        symbols = ["BTCUSDT", "ETHUSDT", "BNBUSDT"]

    logger.info(f"[Prepopulate] Iniciando download de {len(symbols)} símbolos...")

    for symbol in symbols:
        try:
            logger.info(f"[Prepopulate] Baixando {symbol}...")
            data, prices, timestamps, issues = await download_and_cache_historical_data(
                symbol=symbol,
                interval="1h",
                days=days,
                force_update=False
            )
            logger.info(f"[Prepopulate] {symbol}: {len(timestamps)} candles salvos")
            if issues:
                logger.warning(f"[Prepopulate] {symbol}: {len(issues)} problemas de qualidade")
        except Exception as e:
            logger.error(f"[Prepopulate] Erro em {symbol}: {e}")

    logger.info("[Prepopulate] Concluído!")
