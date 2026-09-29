"""
Cache de features por (símbolo, timeframe) — o maior ganho de velocidade da
busca larga (Semana 2, requisito 2).

Sem isto, cada configuração recomputa rolling means, desvios, ATR, z-scores e
canais sobre a mesma série. Com 4 famílias × centenas de configs × N símbolos ×
M timeframes, isso é a conta inteira.

Estratégia:
  * o painel bruto (OHLCV resampleado) vem uma vez do SQLite e vai para um
    parquet em `cache/panels/`;
  * as features derivadas são calculadas uma vez por (símbolo, tf) e gravadas em
    `cache/features/` como pickle de DataFrame;
  * os workers de multiprocessing leem o arquivo do disco, então o IPC carrega
    apenas (família, símbolo, tf, params) e não DataFrames inteiros.

Formato: pickle e não parquet — o ambiente não tem pyarrow nem fastparquet, e
adicionar um engine de colunar não paga para um cache local de séries numéricas.

Só features com janela — nada que olhe o futuro. Todo indicador é deslocado em
uma barra no ponto de uso (responsabilidade das famílias, ver `families/base.py`).
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, Optional

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "cache"
PANEL_DIR = CACHE_DIR / "panels"
FEATURE_DIR = CACHE_DIR / "features"

TF_MINUTES = {"15m": 15, "30m": 30, "1h": 60, "2h": 120, "4h": 240, "1d": 1440}

# Janelas padrão das features. Mantidas fixas de propósito: a busca varia os
# PARÂMETROS DAS FAMÍLIAS, não o conjunto de features — assim o cache é estável
# e o n_trials fica contabilizável.
MA_WINDOWS = (10, 20, 50, 100, 200)
VOL_WINDOWS = (20, 50, 100)
CHANNEL_WINDOWS = (20, 55, 100)
Z_WINDOWS = (20, 50, 100)

_FEATURE_VERSION = "v1"


@dataclass
class Panel:
    """OHLCV + features de um (símbolo, timeframe)."""

    symbol: str
    timeframe: str
    bar_minutes: int
    df: pd.DataFrame

    @property
    def close(self) -> np.ndarray:
        return self.df["close"].to_numpy(dtype=np.float64)

    @property
    def timestamp(self) -> np.ndarray:
        return self.df["timestamp"].to_numpy(dtype=np.int64)

    def slice_ms(self, start_ms: Optional[int] = None, end_ms: Optional[int] = None) -> "Panel":
        d = self.df
        if start_ms is not None:
            d = d[d["timestamp"] >= int(start_ms)]
        if end_ms is not None:
            d = d[d["timestamp"] <= int(end_ms)]
        return Panel(self.symbol, self.timeframe, self.bar_minutes, d.reset_index(drop=True))

    def __len__(self) -> int:
        return len(self.df)


def _key(symbol: str, timeframe: str) -> str:
    return f"{symbol.upper()}_{timeframe}_{_FEATURE_VERSION}"


def _feature_path(symbol: str, timeframe: str) -> Path:
    return FEATURE_DIR / f"{_key(symbol, timeframe)}.pkl"


def resample_ohlcv(df_5m: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """Resample de 5m para `minutes`. Espera index datetime e coluna timestamp."""
    if minutes == 5:
        out = df_5m.copy()
    else:
        out = (
            df_5m.resample(f"{minutes}min")
            .agg(
                {
                    "timestamp": "first",
                    "open": "first",
                    "high": "max",
                    "low": "min",
                    "close": "last",
                    "volume": "sum",
                }
            )
            .dropna()
        )
    return out.reset_index(drop=True)


def compute_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Features com janela, todas causais (usam só o passado até a barra atual).

    Quem consome é responsável por deslocar em 1 barra antes de decidir posição
    — ver `families/base.py::shift_signal`.
    """
    out = df.copy()
    c = out["close"].astype(float)
    h = out["high"].astype(float)
    l = out["low"].astype(float)

    out["ret"] = c.pct_change().fillna(0.0)
    out["logret"] = np.log(c / c.shift(1)).fillna(0.0)

    for w in MA_WINDOWS:
        out[f"sma_{w}"] = c.rolling(w, min_periods=w).mean()
        out[f"ema_{w}"] = c.ewm(span=w, adjust=False, min_periods=w).mean()

    for w in VOL_WINDOWS:
        out[f"vol_{w}"] = out["ret"].rolling(w, min_periods=w).std(ddof=1)

    # True Range / ATR — base para sizing por volatilidade
    prev_c = c.shift(1)
    tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    out["tr"] = tr
    for w in (14, 20, 50):
        out[f"atr_{w}"] = tr.rolling(w, min_periods=w).mean()

    # Canais de Donchian — base das famílias de breakout
    for w in CHANNEL_WINDOWS:
        out[f"hh_{w}"] = h.rolling(w, min_periods=w).max()
        out[f"ll_{w}"] = l.rolling(w, min_periods=w).min()

    # Z-scores do preço — base das famílias de reversão por banda
    for w in Z_WINDOWS:
        m = c.rolling(w, min_periods=w).mean()
        s = c.rolling(w, min_periods=w).std(ddof=1)
        out[f"z_{w}"] = (c - m) / s.replace(0.0, np.nan)

    # Momentum simples em múltiplos horizontes (também usado no cross-sectional)
    for w in (10, 20, 50, 100):
        out[f"mom_{w}"] = c.pct_change(w)

    return out


async def build_panel(
    symbol: str,
    timeframe: str,
    days: int,
    *,
    include_holdout: bool = True,
    force: bool = False,
) -> Optional[Panel]:
    """
    Materializa (símbolo, timeframe) em cache. `include_holdout=True` porque o
    PAINEL contém o histórico inteiro; quem restringe ao treino é o `slice_ms`
    do chamador, usando a fronteira de `config/holdout.py`. Isso mantém um único
    cache em disco e deixa o corte explícito no ponto de uso.
    """
    FEATURE_DIR.mkdir(parents=True, exist_ok=True)
    path = _feature_path(symbol, timeframe)
    minutes = TF_MINUTES[timeframe]

    if path.exists() and not force:
        return Panel(symbol.upper(), timeframe, minutes, pd.read_pickle(path))

    from backend.core.data.central import get_klines_central

    df_5m = await get_klines_central(
        symbol, "5m", days, ensure_download=False, include_holdout=include_holdout
    )
    if df_5m is None or len(df_5m) < 500:
        return None

    df = resample_ohlcv(df_5m, minutes)
    if len(df) < 300:
        return None
    feats = compute_features(df)
    feats.to_pickle(path)
    return Panel(symbol.upper(), timeframe, minutes, feats)


def load_panel(symbol: str, timeframe: str) -> Optional[Panel]:
    """Lê do cache. Usado pelos workers de multiprocessing (sem async, sem DB)."""
    path = _feature_path(symbol, timeframe)
    if not path.exists():
        return None
    return Panel(symbol.upper(), timeframe, TF_MINUTES[timeframe], pd.read_pickle(path))


def cache_status() -> Dict[str, int]:
    if not FEATURE_DIR.exists():
        return {}
    out = {}
    for p in sorted(FEATURE_DIR.glob("*.pkl")):
        out[p.stem] = p.stat().st_size
    return out
