"""
Terminals Module - Definição de Terminais para GP

Terminais são os nós folha da árvore GP:
- Dados de mercado (Open, High, Low, Close, Volume)
- Indicadores técnicos (RSI, MACD, Bollinger Bands, etc.)
- Constantes evolutivas (valores numéricos gerados pelo algoritmo)
- Filtros de Econofísica (Hurst, Entropia)
"""

from typing import Any, Callable, Optional
import numpy as np
import pandas as pd

# Tenta importar pandas_ta (opcional)
try:
    import pandas_ta as ta
    HAS_PANDAS_TA = True
except ImportError:
    HAS_PANDAS_TA = False
    # Define funções dummy para compatibilidade
    class DummyTA:
        @staticmethod
        def rsi(*args, **kwargs):
            return np.array([])
        @staticmethod
        def macd(*args, **kwargs):
            return (np.array([]), np.array([]), np.array([]))
        @staticmethod
        def bbands(*args, **kwargs):
            return (np.array([]), np.array([]), np.array([]))
        @staticmethod
        def atr(*args, **kwargs):
            return np.array([])
        @staticmethod
        def sma(*args, **kwargs):
            return np.array([])
        @staticmethod
        def ema(*args, **kwargs):
            return np.array([])
        @staticmethod
        def vwap(*args, **kwargs):
            return np.array([])
    ta = DummyTA()


# ============================================================================
# TERMINAIS DE DADOS DE MERCADO
# ============================================================================

def terminal_open(data: dict) -> np.ndarray:
    """Retorna série de preços de abertura."""
    return data.get('open', np.array([]))


def terminal_high(data: dict) -> np.ndarray:
    """Retorna série de preços máximos."""
    return data.get('high', np.array([]))


def terminal_low(data: dict) -> np.ndarray:
    """Retorna série de preços mínimos."""
    return data.get('low', np.array([]))


def terminal_close(data: dict) -> np.ndarray:
    """Retorna série de preços de fechamento."""
    return data.get('close', np.array([]))


def terminal_volume(data: dict) -> np.ndarray:
    """Retorna série de volumes."""
    return data.get('volume', np.array([]))


def terminal_vwap(data: dict, period: int = 20) -> np.ndarray:
    """
    Volume Weighted Average Price (VWAP).
    
    Args:
        data: Dicionário com dados de mercado
        period: Período para cálculo (padrão: 20)
    """
    close = data.get('close', np.array([]))
    volume = data.get('volume', np.array([]))
    
    if len(close) == 0 or len(volume) == 0:
        return np.array([])
    
    if not HAS_PANDAS_TA:
        # Fallback: cálculo simples de VWAP
        if len(close) < period:
            return np.zeros(len(close))
        typical_price = close  # Simplificado: usa close como typical price
        pv = typical_price * volume  # Price * Volume
        vwap = np.convolve(pv, np.ones(period), mode='valid') / np.convolve(volume, np.ones(period), mode='valid')
        return np.concatenate([np.zeros(period-1), vwap])
    
    # Calcula VWAP usando pandas_ta
    vwap = ta.vwap(high=close, low=close, close=close, volume=volume, length=period)
    arr = vwap.values if hasattr(vwap, 'values') else np.array(vwap)
    return np.nan_to_num(arr)


# ============================================================================
# TERMINAIS DE INDICADORES TÉCNICOS
# ============================================================================

def terminal_rsi(data: dict, period: int = 14) -> np.ndarray:
    """Relative Strength Index (RSI)."""
    if not HAS_PANDAS_TA:
        # Fallback: cálculo simples de RSI
        close = data.get('close', np.array([]))
        if len(close) < period + 1:
            return np.zeros(len(close))
        # Implementação simplificada de RSI
        delta = np.diff(close)
        gain = np.where(delta > 0, delta, 0)
        loss = np.where(delta < 0, -delta, 0)
        avg_gain = np.convolve(gain, np.ones(period)/period, mode='valid')
        avg_loss = np.convolve(loss, np.ones(period)/period, mode='valid')
        rs = avg_gain / (avg_loss + 1e-10)
        rsi = 100 - (100 / (1 + rs))
        return np.concatenate([np.zeros(period), rsi])
    
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    
    rsi = ta.rsi(close, length=period)
    arr = rsi.values if hasattr(rsi, 'values') else np.array(rsi)
    return np.nan_to_num(arr)


def terminal_macd(data: dict, fast: int = 12, slow: int = 26, signal: int = 9) -> np.ndarray:
    """
    MACD (Moving Average Convergence Divergence).
    
    Retorna a linha MACD (não o histograma).
    """
    if not HAS_PANDAS_TA:
        # Fallback: cálculo simples de MACD
        close = data.get('close', np.array([]))
        if len(close) < slow:
            return np.zeros(len(close))
        # EMA rápida e lenta
        ema_fast = np.convolve(close, np.exp(np.linspace(-1, 0, fast)), mode='same')
        ema_slow = np.convolve(close, np.exp(np.linspace(-1, 0, slow)), mode='same')
        macd_line = ema_fast - ema_slow
        return macd_line
    
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    
    macd_result = ta.macd(close, fast=fast, slow=slow, signal=signal)
    # Retorna a linha MACD (primeira coluna)
    if isinstance(macd_result, tuple):
        arr = macd_result[0].values if hasattr(macd_result[0], 'values') else np.array(macd_result[0])
        return np.nan_to_num(arr)
    arr = macd_result.values if hasattr(macd_result, 'values') else np.array(macd_result)
    return np.nan_to_num(arr)


def terminal_bb_upper(data: dict, period: int = 20, std: float = 2.0) -> np.ndarray:
    """Banda superior de Bollinger Bands."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    
    if not HAS_PANDAS_TA:
        # Fallback: cálculo simples de Bollinger Bands
        if len(close) < period:
            return np.zeros(len(close))
        sma = np.convolve(close, np.ones(period)/period, mode='valid')
        std_dev = np.array([np.std(close[i:i+period]) for i in range(len(close)-period+1)])
        upper = sma + (std * std_dev)
        return np.concatenate([np.zeros(period-1), upper])
    
    bb = ta.bbands(close, length=period, std=std)
    if isinstance(bb, tuple):
        arr = bb[0].values if hasattr(bb[0], 'values') else np.array(bb[0])  # Upper band
    else:
        arr = bb.values if hasattr(bb, 'values') else np.array(bb)
    return np.nan_to_num(arr)


def terminal_bb_lower(data: dict, period: int = 20, std: float = 2.0) -> np.ndarray:
    """Banda inferior de Bollinger Bands."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    
    if not HAS_PANDAS_TA:
        # Fallback: cálculo simples de Bollinger Bands
        if len(close) < period:
            return np.zeros(len(close))
        sma = np.convolve(close, np.ones(period)/period, mode='valid')
        std_dev = np.array([np.std(close[i:i+period]) for i in range(len(close)-period+1)])
        lower = sma - (std * std_dev)
        return np.concatenate([np.zeros(period-1), lower])
    
    bb = ta.bbands(close, length=period, std=std)
    if isinstance(bb, tuple):
        arr = bb[2].values if hasattr(bb[2], 'values') else np.array(bb[2])  # Lower band
    else:
        arr = bb.values if hasattr(bb, 'values') else np.array(bb)
    return np.nan_to_num(arr)


def terminal_atr(data: dict, period: int = 14) -> np.ndarray:
    """Average True Range (ATR)."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    
    if len(close) == 0:
        return np.array([])
    
    if not HAS_PANDAS_TA:
        # Fallback: cálculo simples de ATR
        if len(close) < period + 1:
            return np.zeros(len(close))
        tr1 = high - low
        tr2 = np.abs(high - np.roll(close, 1))
        tr3 = np.abs(low - np.roll(close, 1))
        tr = np.maximum(tr1, np.maximum(tr2, tr3))
        tr[0] = tr1[0]  # Primeiro valor
        atr = np.convolve(tr, np.ones(period)/period, mode='valid')
        return np.concatenate([np.zeros(period-1), atr])
    
    atr = ta.atr(high=high, low=low, close=close, length=period)
    arr = atr.values if hasattr(atr, 'values') else np.array(atr)
    return np.nan_to_num(arr)


def terminal_sma(data: dict, period: int = 20) -> np.ndarray:
    """Simple Moving Average (SMA)."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    
    if not HAS_PANDAS_TA:
        # Fallback: cálculo simples de SMA
        if len(close) < period:
            return np.zeros(len(close))
        sma = np.convolve(close, np.ones(period)/period, mode='valid')
        return np.concatenate([np.zeros(period-1), sma])
    
    sma = ta.sma(close, length=period)
    arr = sma.values if hasattr(sma, 'values') else np.array(sma)
    return np.nan_to_num(arr)


def terminal_ema(data: dict, period: int = 20) -> np.ndarray:
    """Exponential Moving Average (EMA)."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    
    if not HAS_PANDAS_TA:
        # Fallback: cálculo simples de EMA
        if len(close) < period:
            return np.zeros(len(close))
        alpha = 2.0 / (period + 1.0)
        ema = np.zeros_like(close)
        ema[0] = close[0]
        for i in range(1, len(close)):
            ema[i] = alpha * close[i] + (1 - alpha) * ema[i-1]
        return ema
    
    ema = ta.ema(close, length=period)
    arr = ema.values if hasattr(ema, 'values') else np.array(ema)
    return np.nan_to_num(arr)


# ============================================================================
# TERMINAIS ADICIONAIS DE TENDÊNCIA, MOMENTUM, VOLATILIDADE E VOLUME
# ============================================================================

def _to_series(arr: np.ndarray) -> pd.Series:
    """Converte numpy array para Series pandas, preservando comprimento."""
    return pd.Series(arr) if len(arr) > 0 else pd.Series(dtype=float)


def terminal_wma(data: dict, period: int = 20) -> np.ndarray:
    """Weighted Moving Average (WMA)."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        # fallback: pesos lineares
        if len(close) < period:
            return np.zeros(len(close))
        weights = np.arange(1, period + 1)
        wma = np.convolve(close, weights[::-1] / weights.sum(), mode='valid')
        return np.concatenate([np.zeros(period - 1), wma])
    wma = ta.wma(_to_series(close), length=period)
    return wma.values if hasattr(wma, 'values') else np.array(wma)


def terminal_hma(data: dict, period: int = 20) -> np.ndarray:
    """Hull Moving Average (HMA)."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        # fallback simples: usa WMA como aproximação
        return terminal_wma(data, period)
    hma = ta.hma(_to_series(close), length=period)
    return hma.values if hasattr(hma, 'values') else np.array(hma)


def terminal_supertrend(data: dict, period: int = 10, multiplier: float = 3.0) -> np.ndarray:
    """SuperTrend - retorna a linha principal de tendência."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    if len(close) == 0 or len(high) == 0 or len(low) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        # fallback grosseiro: média de close +/- ATR
        base = terminal_sma(data, period)
        atr = terminal_atr(data, period)
        return base - multiplier * atr
    st = ta.supertrend(
        high=_to_series(high), low=_to_series(low), close=_to_series(close),
        length=period, multiplier=multiplier
    )
    # pega a primeira coluna (linha principal)
    if hasattr(st, "iloc"):
        series = st.iloc[:, 0]
    elif isinstance(st, (list, tuple)) and len(st) > 0:
        series = st[0]
    else:
        series = st
    return series.values if hasattr(series, "values") else np.array(series)


def terminal_psar(data: dict) -> np.ndarray:
    """Parabolic SAR."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    if len(close) == 0 or len(high) == 0 or len(low) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        # fallback: retorna close deslocado como pseudo-sar
        sar = np.roll(close, 1)
        sar[0] = close[0]
        return sar
    psar = ta.psar(high=_to_series(high), low=_to_series(low), close=_to_series(close))
    # psar normalmente retorna série única
    if hasattr(psar, "values"):
        return psar.values
    if isinstance(psar, (list, tuple)) and len(psar) > 0:
        s = psar[0]
        return s.values if hasattr(s, "values") else np.array(s)
    return np.array(psar)


def terminal_ichimoku_conversion(data: dict) -> np.ndarray:
    """Ichimoku Conversion Line (Tenkan-sen)."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    if len(close) == 0 or len(high) == 0 or len(low) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        # fallback: média de max/min de 9 períodos
        period = 9
        if len(close) < period:
            return np.zeros(len(close))
        highest = pd.Series(high).rolling(period).max()
        lowest = pd.Series(low).rolling(period).min()
        tenkan = (highest + lowest) / 2.0
        tenkan = tenkan.to_numpy()
        return np.nan_to_num(tenkan)
    ich = ta.ichimoku(
        high=_to_series(high), low=_to_series(low), close=_to_series(close)
    )
    # pandas_ta.ichimoku pode retornar DataFrame ou tuple; pegamos primeira coluna
    if isinstance(ich, tuple):
        ich = ich[0]
    series = ich.iloc[:, 0] if hasattr(ich, "iloc") else ich
    return series.values if hasattr(series, "values") else np.array(series)


def terminal_ichimoku_base(data: dict) -> np.ndarray:
    """Ichimoku Base Line (Kijun-sen)."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    if len(close) == 0 or len(high) == 0 or len(low) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        # fallback: média de max/min de 26 períodos
        period = 26
        if len(close) < period:
            return np.zeros(len(close))
        highest = pd.Series(high).rolling(period).max()
        lowest = pd.Series(low).rolling(period).min()
        kijun = (highest + lowest) / 2.0
        kijun = kijun.to_numpy()
        return np.nan_to_num(kijun)
    ich = ta.ichimoku(
        high=_to_series(high), low=_to_series(low), close=_to_series(close)
    )
    if isinstance(ich, tuple):
        ich = ich[0]
    series = ich.iloc[:, 1] if hasattr(ich, "iloc") else ich
    return series.values if hasattr(series, "values") else np.array(series)


def terminal_stoch_k(data: dict, k: int = 14, d: int = 3, smooth: int = 3) -> np.ndarray:
    """Stochastic Oscillator %K."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        # fallback: cálculo simplificado
        if len(close) < k:
            return np.zeros(len(close))
        high_k = pd.Series(high).rolling(k).max()
        low_k = pd.Series(low).rolling(k).min()
        k_line = (pd.Series(close) - low_k) / (high_k - low_k + 1e-10) * 100
        return np.nan_to_num(k_line.to_numpy())
    stoch = ta.stoch(
        high=_to_series(high), low=_to_series(low), close=_to_series(close),
        k=k, d=d, smooth_k=smooth
    )
    series = stoch.iloc[:, 0] if hasattr(stoch, "iloc") else stoch
    return series.values if hasattr(series, "values") else np.array(series)


def terminal_stoch_d(data: dict, k: int = 14, d: int = 3, smooth: int = 3) -> np.ndarray:
    """Stochastic Oscillator %D."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        # fallback: média móvel de %K
        k_line = terminal_stoch_k(data, k=k, d=d, smooth=smooth)
        return terminal_sma({'close': k_line}, period=d)
    stoch = ta.stoch(
        high=_to_series(high), low=_to_series(low), close=_to_series(close),
        k=k, d=d, smooth_k=smooth
    )
    series = stoch.iloc[:, 1] if hasattr(stoch, "iloc") else stoch
    return series.values if hasattr(series, "values") else np.array(series)


def terminal_roc(data: dict, period: int = 10) -> np.ndarray:
    """Rate of Change."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        if len(close) < period:
            return np.zeros(len(close))
        roc = np.concatenate([np.zeros(period), (close[period:] - close[:-period]) / (close[:-period] + 1e-10)])
        return roc
    roc = ta.roc(_to_series(close), length=period)
    return roc.values if hasattr(roc, "values") else np.array(roc)


def terminal_mom(data: dict, period: int = 10) -> np.ndarray:
    """Momentum."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        if len(close) < period:
            return np.zeros(len(close))
        mom = np.concatenate([np.zeros(period), close[period:] - close[:-period]])
        return mom
    mom = ta.mom(_to_series(close), length=period)
    return mom.values if hasattr(mom, "values") else np.array(mom)


def terminal_cci(data: dict, period: int = 20) -> np.ndarray:
    """Commodity Channel Index."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        tp = (high + low + close) / 3.0
        if len(tp) < period:
            return np.zeros(len(close))
        sma = pd.Series(tp).rolling(period).mean()
        mad = pd.Series(tp).rolling(period).apply(lambda x: np.mean(np.abs(x - x.mean())))
        cci = (tp - sma.to_numpy()) / (0.015 * (mad.to_numpy() + 1e-10))
        return np.nan_to_num(cci)
    cci = ta.cci(_to_series(high), _to_series(low), _to_series(close), length=period)
    return cci.values if hasattr(cci, "values") else np.array(cci)


def terminal_williams_r(data: dict, period: int = 14) -> np.ndarray:
    """Williams %R."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        if len(close) < period:
            return np.zeros(len(close))
        highest = pd.Series(high).rolling(period).max()
        lowest = pd.Series(low).rolling(period).min()
        wr = -100 * (highest - close) / (highest - lowest + 1e-10)
        return np.nan_to_num(wr.to_numpy())
    wr = ta.willr(_to_series(high), _to_series(low), _to_series(close), length=period)
    return wr.values if hasattr(wr, "values") else np.array(wr)


def terminal_ao(data: dict) -> np.ndarray:
    """Awesome Oscillator."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    if len(high) == 0 or len(low) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        median = (high + low) / 2.0
        fast = terminal_sma({'close': median}, period=5)
        slow = terminal_sma({'close': median}, period=34)
        min_len = min(len(fast), len(slow))
        return fast[:min_len] - slow[:min_len]
    ao = ta.ao(_to_series(high), _to_series(low))
    return ao.values if hasattr(ao, "values") else np.array(ao)


def terminal_bb_width(data: dict, period: int = 20, std: float = 2.0) -> np.ndarray:
    """Largura das Bandas de Bollinger (Upper - Lower)."""
    upper = terminal_bb_upper(data, period=period, std=std)
    lower = terminal_bb_lower(data, period=period, std=std)
    min_len = min(len(upper), len(lower))
    if min_len == 0:
        return np.array([])
    return upper[:min_len] - lower[:min_len]


def terminal_kc(data: dict, period: int = 20, multiplier: float = 2.0) -> np.ndarray:
    """Keltner Channels - retorna a banda central."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        # média de typical price
        tp = (high + low + close) / 3.0
        return terminal_sma({'close': tp}, period=period)
    kc = ta.kc(_to_series(high), _to_series(low), _to_series(close), length=period, scalar=multiplier)
    # pega linha média
    if hasattr(kc, "iloc"):
        series = kc.iloc[:, 1]  # middle band
    else:
        series = kc
    return series.values if hasattr(series, "values") else np.array(series)


def terminal_stddev(data: dict, period: int = 20) -> np.ndarray:
    """Desvio padrão rolante do fechamento."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        if len(close) < period:
            return np.zeros(len(close))
        std = pd.Series(close).rolling(period).std()
        return np.nan_to_num(std.to_numpy())
    std = ta.stdev(_to_series(close), length=period)
    return std.values if hasattr(std, "values") else np.array(std)


def terminal_zscore(data: dict, period: int = 20) -> np.ndarray:
    """Z-Score do fechamento (distância da média em desvios padrão)."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    s = pd.Series(close)
    mean = s.rolling(period).mean()
    std = s.rolling(period).std()
    z = (s - mean) / (std + 1e-10)
    return np.nan_to_num(z.to_numpy())


def terminal_mad(data: dict, period: int = 20) -> np.ndarray:
    """Mean Absolute Deviation rolante."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    s = pd.Series(close)
    mad = s.rolling(period).apply(lambda x: np.mean(np.abs(x - x.mean())))
    return np.nan_to_num(mad.to_numpy())


def terminal_twap(data: dict, period: int = 20) -> np.ndarray:
    """Time Weighted Average Price."""
    close = data.get('close', np.array([]))
    if len(close) == 0:
        return np.array([])
    s = pd.Series(close)
    weights = np.arange(1, period + 1)
    twap = s.rolling(period).apply(lambda x: np.dot(x, weights[-len(x):]) / weights[-len(x):].sum())
    return np.nan_to_num(twap.to_numpy())


def terminal_obv(data: dict) -> np.ndarray:
    """On-Balance Volume."""
    close = data.get('close', np.array([]))
    volume = data.get('volume', np.array([]))
    if len(close) == 0 or len(volume) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        obv = np.zeros(len(close))
        for i in range(1, len(close)):
            if close[i] > close[i - 1]:
                obv[i] = obv[i - 1] + volume[i]
            elif close[i] < close[i - 1]:
                obv[i] = obv[i - 1] - volume[i]
            else:
                obv[i] = obv[i - 1]
        return obv
    obv = ta.obv(_to_series(close), _to_series(volume))
    return obv.values if hasattr(obv, "values") else np.array(obv)


def terminal_cmf(data: dict, period: int = 20) -> np.ndarray:
    """Chaikin Money Flow."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    volume = data.get('volume', np.array([]))
    if len(close) == 0 or len(volume) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        mf_mult = ((close - low) - (high - close)) / ((high - low) + 1e-10)
        mf_vol = mf_mult * volume
        mfv = pd.Series(mf_vol).rolling(period).sum()
        vol_sum = pd.Series(volume).rolling(period).sum()
        cmf = mfv / (vol_sum + 1e-10)
        return np.nan_to_num(cmf.to_numpy())
    cmf = ta.cmf(_to_series(high), _to_series(low), _to_series(close), _to_series(volume), length=period)
    return cmf.values if hasattr(cmf, "values") else np.array(cmf)


def terminal_mfi(data: dict, period: int = 14) -> np.ndarray:
    """Money Flow Index."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    volume = data.get('volume', np.array([]))
    if len(close) == 0 or len(volume) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        tp = (high + low + close) / 3.0
        mf = tp * volume
        pos_mf = np.where(tp > np.roll(tp, 1), mf, 0.0)
        neg_mf = np.where(tp < np.roll(tp, 1), mf, 0.0)
        pmf = pd.Series(pos_mf).rolling(period).sum()
        nmf = pd.Series(neg_mf).rolling(period).sum()
        mfr = pmf / (nmf + 1e-10)
        mfi = 100 - (100 / (1 + mfr))
        return np.nan_to_num(mfi.to_numpy())
    mfi = ta.mfi(_to_series(high), _to_series(low), _to_series(close), _to_series(volume), length=period)
    return mfi.values if hasattr(mfi, "values") else np.array(mfi)


def terminal_adl(data: dict) -> np.ndarray:
    """Accumulation/Distribution Line."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    close = data.get('close', np.array([]))
    volume = data.get('volume', np.array([]))
    if len(close) == 0 or len(volume) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        mfm = ((close - low) - (high - close)) / ((high - low) + 1e-10)
        mfv = mfm * volume
        return np.cumsum(mfv)
    adl = ta.ad(_to_series(high), _to_series(low), _to_series(close), _to_series(volume))
    return adl.values if hasattr(adl, "values") else np.array(adl)


def terminal_eom(data: dict, period: int = 14) -> np.ndarray:
    """Ease of Movement."""
    high = data.get('high', np.array([]))
    low = data.get('low', np.array([]))
    volume = data.get('volume', np.array([]))
    if len(high) == 0 or len(low) == 0 or len(volume) == 0:
        return np.array([])
    if not HAS_PANDAS_TA:
        mid = (high + low) / 2.0
        dm = mid - np.roll(mid, 1)
        br = (high - low) / (volume + 1e-10)
        eom = dm / (br + 1e-10)
        eom[0] = 0.0
        return pd.Series(eom).rolling(period).mean().fillna(0.0).to_numpy()
    eom = ta.eom(_to_series(high), _to_series(low), _to_series(volume), length=period)
    return eom.values if hasattr(eom, "values") else np.array(eom)


# ============================================================================
# TERMINAIS DE ECONOFÍSICA
# ============================================================================

def terminal_hurst(data: dict, window: int = 252) -> np.ndarray:
    """
    Expoente de Hurst rolante.
    
    Nota: Este terminal requer cálculo prévio via physics_lab.
    O valor deve estar no dicionário 'data' sob a chave 'hurst'.
    """
    hurst = data.get('hurst', np.array([]))
    if len(hurst) == 0:
        # Se não fornecido, retorna array de zeros (não deve ser usado)
        return np.zeros(data.get('close', np.array([])).shape[0])
    return hurst


def terminal_entropy(data: dict, window: int = 252) -> np.ndarray:
    """
    Entropia de Shannon rolante.
    
    Nota: Este terminal requer cálculo prévio via physics_lab.
    O valor deve estar no dicionário 'data' sob a chave 'entropy'.
    """
    entropy = data.get('entropy', np.array([]))
    if len(entropy) == 0:
        # Se não fornecido, retorna array de zeros
        return np.zeros(data.get('close', np.array([])).shape[0])
    return entropy


# ============================================================================
# TERMINAIS DE CONSTANTES (EVOLUTIVAS)
# ============================================================================

def terminal_constant(value: float) -> float:
    """
    Constante evolutiva.
    
    Este valor será evoluído pelo algoritmo genético.
    """
    return value


# ============================================================================
# DICIONÁRIO DE TERMINAIS
# ============================================================================

TERMINAL_MARKET_DATA = {
    'open': (terminal_open, dict, np.ndarray),
    'high': (terminal_high, dict, np.ndarray),
    'low': (terminal_low, dict, np.ndarray),
    'close': (terminal_close, dict, np.ndarray),
    'volume': (terminal_volume, dict, np.ndarray),
    'vwap': (terminal_vwap, dict, np.ndarray),
}

TERMINAL_TECHNICAL = {
    'rsi': (terminal_rsi, dict, np.ndarray),
    'macd': (terminal_macd, dict, np.ndarray),
    'bb_upper': (terminal_bb_upper, dict, np.ndarray),
    'bb_lower': (terminal_bb_lower, dict, np.ndarray),
    'atr': (terminal_atr, dict, np.ndarray),
    'sma': (terminal_sma, dict, np.ndarray),
    'ema': (terminal_ema, dict, np.ndarray),
    'wma': (terminal_wma, dict, np.ndarray),
    'hma': (terminal_hma, dict, np.ndarray),
    'supertrend': (terminal_supertrend, dict, np.ndarray),
    'psar': (terminal_psar, dict, np.ndarray),
    'ichimoku_conv': (terminal_ichimoku_conversion, dict, np.ndarray),
    'ichimoku_base': (terminal_ichimoku_base, dict, np.ndarray),
    'stoch_k': (terminal_stoch_k, dict, np.ndarray),
    'stoch_d': (terminal_stoch_d, dict, np.ndarray),
    'roc': (terminal_roc, dict, np.ndarray),
    'mom': (terminal_mom, dict, np.ndarray),
    'cci': (terminal_cci, dict, np.ndarray),
    'williams_r': (terminal_williams_r, dict, np.ndarray),
    'ao': (terminal_ao, dict, np.ndarray),
    'bb_width': (terminal_bb_width, dict, np.ndarray),
    'kc': (terminal_kc, dict, np.ndarray),
    'stddev': (terminal_stddev, dict, np.ndarray),
    'zscore': (terminal_zscore, dict, np.ndarray),
    'mad': (terminal_mad, dict, np.ndarray),
    'twap': (terminal_twap, dict, np.ndarray),
    'obv': (terminal_obv, dict, np.ndarray),
    'cmf': (terminal_cmf, dict, np.ndarray),
    'mfi': (terminal_mfi, dict, np.ndarray),
    'adl': (terminal_adl, dict, np.ndarray),
    'eom': (terminal_eom, dict, np.ndarray),
}

TERMINAL_PHYSICS = {
    'hurst': (terminal_hurst, dict, np.ndarray),
    'entropy': (terminal_entropy, dict, np.ndarray),
}

ALL_TERMINALS = {
    **TERMINAL_MARKET_DATA,
    **TERMINAL_TECHNICAL,
    **TERMINAL_PHYSICS,
}


def get_terminal_set() -> dict:
    """
    Retorna dicionário completo de terminais para uso no DEAP.
    
    Returns:
        Dicionário com nome do terminal como chave e tupla (função, tipo_input, tipo_output)
    """
    return ALL_TERMINALS.copy()
