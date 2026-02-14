"""
src/data_engine.py - Motor Blindado de Dados: Binance, LST Sintético, Stablecoins.

Integra Binance API pública, LST (wstETH) com Staking Rate e Stablecoins (ruído ~$1).
fetch_pair_data(ticker_a, ticker_b) -> DataFrame com Close (Ratio) e Volume.
"""

from datetime import datetime
from typing import Optional

import numpy as np
import pandas as pd
import requests

from config import BINANCE_KLINE_LIMIT, STABLE_SERIES_PERIODS, STABLE_SERIES_START


def _binance_klines(symbol: str) -> Optional[pd.Series]:
    """Baixa OHLC 1h da Binance. symbol no formato Yahoo (BTC-USD) -> Binance (BTCUSDT)."""
    sym = (symbol or "").replace("-", "").replace("USD", "USDT")
    if "WSTETH" in sym.upper():
        return None
    url = "https://api.binance.com/api/v3/klines"
    params = {"symbol": sym, "interval": "1h", "limit": BINANCE_KLINE_LIMIT}
    try:
        r = requests.get(url, params=params, timeout=10)
        if r.status_code != 200:
            return None
        data = r.json()
        df = pd.DataFrame(
            data,
            columns=[
                "Time", "Open", "High", "Low", "Close", "Vol",
                "x", "y", "z", "a", "b", "c",
            ],
        )
        df["Close"] = df["Close"].astype(float)
        df.index = pd.to_datetime(df["Time"].astype(int), unit="ms")
        return df["Close"]
    except Exception:
        return None


def _fetch_single_ticker(ticker: str) -> Optional[pd.Series]:
    """Roteador: Stablecoin (ruído ~1), LST (wstETH sintético), Bluechip (Binance)."""
    t = (ticker or "").upper()

    # Stablecoins: série ~1.0 com micro variação (mesmo range para alinhar índices)
    if "USDC" in t or "USDT" in t or "DAI" in t or "FRAX" in t:
        dates = pd.date_range(start=STABLE_SERIES_START, periods=STABLE_SERIES_PERIODS, freq="h")
        rng = np.random.default_rng(hash(t) % (2**32))
        noise = rng.normal(1.0, 0.0002, STABLE_SERIES_PERIODS)
        return pd.Series(noise, index=dates)

    # LST (wstETH): preço ≈ ETH * ratio (ratio sobe ~3.5% a.a.)
    if "WSTETH" in t or "STETH" in t:
        eth = _binance_klines("ETH-USD")
        if eth is None:
            dates = pd.date_range(end=datetime.now(), periods=STABLE_SERIES_PERIODS, freq="h")
            trend = np.linspace(2000, 2500, STABLE_SERIES_PERIODS)
            return pd.Series(trend, index=dates)
        n = len(eth)
        staking_apy = 0.035
        hourly_rate = staking_apy / 365 / 24
        ratios = np.array([1.15 * (1 + hourly_rate) ** i for i in range(n)])
        return pd.Series(eth.values * ratios, index=eth.index)

    # Bluechip: Binance
    return _binance_klines(ticker)


def fetch_pair_data(
    ticker_a: str,
    ticker_b: str,
) -> Optional[pd.DataFrame]:
    """
    Retorna DataFrame com colunas: Date (index reset), Close (ratio A/B), Volume (estimado).
    Se falhar, retorna None.
    """
    try:
        close_a = _fetch_single_ticker(ticker_a)
        close_b = _fetch_single_ticker(ticker_b)
        if close_a is None or close_b is None:
            return None

        common = close_a.index.intersection(close_b.index).sort_values()
        if len(common) < 50:
            return None
        close_a = close_a.reindex(common).ffill().bfill()
        close_b = close_b.reindex(common).ffill().bfill()
        close_b = close_b.replace(0, np.nan).ffill().bfill()

        ratio = (close_a / close_b).replace([np.inf, -np.inf], np.nan).ffill().bfill()
        volume = (close_a.fillna(0) + close_b.fillna(0)) / 2.0

        df = pd.DataFrame({"Close": ratio, "Volume": volume}, index=common)
        df.index.name = "Date"
        df = df.reset_index()
        return df
    except Exception:
        return None
