"""
Technical Indicators Module - Indicadores Técnicos como Building Blocks para GP

Implementa indicadores técnicos otimizados com Numba para uso em Programação Genética.
Cada indicador é uma primitiva que pode ser combinada pelo algoritmo genético.

Categorias:
- Médias Móveis (SMA, EMA, WMA, DEMA, TEMA)
- Momentum (RSI, Stochastic, CCI, Williams %R, ROC)
- Tendência (MACD, ADX, Aroon, Parabolic SAR)
- Volatilidade (Bollinger Bands, ATR, Keltner Channel)
- Volume (OBV, MFI, VWAP, AD Line)
- Price Action (Higher High, Lower Low, Candle Patterns)
"""

import numpy as np
from typing import Tuple, Optional
from functools import lru_cache

# Tenta importar numba, fallback para versão pura Python se não disponível
try:
    from numba import jit, prange
    HAS_NUMBA = True
except ImportError:
    HAS_NUMBA = False
    # Decorator noop se numba não disponível
    def jit(*args, **kwargs):
        def decorator(func):
            return func
        return decorator
    prange = range


# ============================================================================
# MÉDIAS MÓVEIS
# ============================================================================

@jit(nopython=True, cache=True)
def sma(data: np.ndarray, period: int) -> np.ndarray:
    """
    Simple Moving Average (SMA).
    
    Args:
        data: Array de preços
        period: Período da média
        
    Returns:
        Array com SMA calculada
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    # Soma inicial
    window_sum = 0.0
    for i in range(period):
        window_sum += data[i]
    result[period - 1] = window_sum / period
    
    # Janela deslizante
    for i in range(period, n):
        window_sum = window_sum - data[i - period] + data[i]
        result[i] = window_sum / period
    
    return result


@jit(nopython=True, cache=True)
def ema(data: np.ndarray, period: int) -> np.ndarray:
    """
    Exponential Moving Average (EMA).
    
    Args:
        data: Array de preços
        period: Período da média
        
    Returns:
        Array com EMA calculada
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    alpha = 2.0 / (period + 1)
    
    # Primeira EMA é SMA
    sma_val = 0.0
    for i in range(period):
        sma_val += data[i]
    sma_val /= period
    result[period - 1] = sma_val
    
    # EMA subsequente
    for i in range(period, n):
        result[i] = alpha * data[i] + (1 - alpha) * result[i - 1]
    
    return result


@jit(nopython=True, cache=True)
def wma(data: np.ndarray, period: int) -> np.ndarray:
    """
    Weighted Moving Average (WMA).
    Pesos lineares: período mais recente tem peso maior.
    
    Args:
        data: Array de preços
        period: Período da média
        
    Returns:
        Array com WMA calculada
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    # Soma dos pesos: 1 + 2 + ... + period = period * (period + 1) / 2
    weight_sum = period * (period + 1) / 2
    
    for i in range(period - 1, n):
        weighted_sum = 0.0
        for j in range(period):
            weight = j + 1
            weighted_sum += data[i - period + 1 + j] * weight
        result[i] = weighted_sum / weight_sum
    
    return result


@jit(nopython=True, cache=True)
def dema(data: np.ndarray, period: int) -> np.ndarray:
    """
    Double Exponential Moving Average (DEMA).
    DEMA = 2 * EMA - EMA(EMA)
    
    Args:
        data: Array de preços
        period: Período da média
        
    Returns:
        Array com DEMA calculada
    """
    ema1 = ema(data, period)
    ema2 = ema(ema1, period)
    
    result = 2 * ema1 - ema2
    return result


@jit(nopython=True, cache=True)
def tema(data: np.ndarray, period: int) -> np.ndarray:
    """
    Triple Exponential Moving Average (TEMA).
    TEMA = 3 * EMA - 3 * EMA(EMA) + EMA(EMA(EMA))
    
    Args:
        data: Array de preços
        period: Período da média
        
    Returns:
        Array com TEMA calculada
    """
    ema1 = ema(data, period)
    ema2 = ema(ema1, period)
    ema3 = ema(ema2, period)
    
    result = 3 * ema1 - 3 * ema2 + ema3
    return result


# ============================================================================
# MOMENTUM
# ============================================================================

@jit(nopython=True, cache=True)
def rsi(data: np.ndarray, period: int = 14) -> np.ndarray:
    """
    Relative Strength Index (RSI).
    
    Args:
        data: Array de preços (close)
        period: Período do RSI (padrão: 14)
        
    Returns:
        Array com RSI (0-100)
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if period <= 0 or period >= n:
        return result
    
    # Calcula ganhos e perdas
    gains = np.zeros(n)
    losses = np.zeros(n)
    
    for i in range(1, n):
        change = data[i] - data[i - 1]
        if change > 0:
            gains[i] = change
        else:
            losses[i] = -change
    
    # Primeira média (SMA)
    avg_gain = 0.0
    avg_loss = 0.0
    for i in range(1, period + 1):
        avg_gain += gains[i]
        avg_loss += losses[i]
    avg_gain /= period
    avg_loss /= period
    
    if avg_loss > 0:
        rs = avg_gain / avg_loss
        result[period] = 100 - (100 / (1 + rs))
    else:
        result[period] = 100.0
    
    # EMA subsequente (Wilder smoothing)
    for i in range(period + 1, n):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        
        if avg_loss > 0:
            rs = avg_gain / avg_loss
            result[i] = 100 - (100 / (1 + rs))
        else:
            result[i] = 100.0
    
    return result


@jit(nopython=True, cache=True)
def stochastic_k(high: np.ndarray, low: np.ndarray, close: np.ndarray, 
                  period: int = 14) -> np.ndarray:
    """
    Stochastic %K.
    %K = (Close - Lowest Low) / (Highest High - Lowest Low) * 100
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        period: Período do Stochastic
        
    Returns:
        Array com %K (0-100)
    """
    n = len(close)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    for i in range(period - 1, n):
        highest = high[i]
        lowest = low[i]
        for j in range(i - period + 1, i):
            if high[j] > highest:
                highest = high[j]
            if low[j] < lowest:
                lowest = low[j]
        
        diff = highest - lowest
        if diff > 0:
            result[i] = ((close[i] - lowest) / diff) * 100
        else:
            result[i] = 50.0
    
    return result


@jit(nopython=True, cache=True)
def stochastic_d(high: np.ndarray, low: np.ndarray, close: np.ndarray,
                  k_period: int = 14, d_period: int = 3) -> np.ndarray:
    """
    Stochastic %D (SMA de %K).
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        k_period: Período do %K
        d_period: Período do %D (SMA de %K)
        
    Returns:
        Array com %D (0-100)
    """
    k = stochastic_k(high, low, close, k_period)
    d = sma(k, d_period)
    return d


@jit(nopython=True, cache=True)
def cci(high: np.ndarray, low: np.ndarray, close: np.ndarray, 
        period: int = 20) -> np.ndarray:
    """
    Commodity Channel Index (CCI).
    CCI = (Typical Price - SMA) / (0.015 * Mean Deviation)
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        period: Período do CCI
        
    Returns:
        Array com CCI
    """
    n = len(close)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    # Typical Price
    tp = (high + low + close) / 3
    
    # SMA do Typical Price
    tp_sma = sma(tp, period)
    
    # Mean Deviation
    for i in range(period - 1, n):
        mean_dev = 0.0
        for j in range(i - period + 1, i + 1):
            mean_dev += abs(tp[j] - tp_sma[i])
        mean_dev /= period
        
        if mean_dev > 0:
            result[i] = (tp[i] - tp_sma[i]) / (0.015 * mean_dev)
        else:
            result[i] = 0.0
    
    return result


@jit(nopython=True, cache=True)
def williams_r(high: np.ndarray, low: np.ndarray, close: np.ndarray,
               period: int = 14) -> np.ndarray:
    """
    Williams %R.
    %R = (Highest High - Close) / (Highest High - Lowest Low) * -100
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        period: Período
        
    Returns:
        Array com Williams %R (-100 a 0)
    """
    n = len(close)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    for i in range(period - 1, n):
        highest = high[i]
        lowest = low[i]
        for j in range(i - period + 1, i):
            if high[j] > highest:
                highest = high[j]
            if low[j] < lowest:
                lowest = low[j]
        
        diff = highest - lowest
        if diff > 0:
            result[i] = ((highest - close[i]) / diff) * -100
        else:
            result[i] = -50.0
    
    return result


@jit(nopython=True, cache=True)
def roc(data: np.ndarray, period: int = 10) -> np.ndarray:
    """
    Rate of Change (ROC).
    ROC = (Close - Close[n]) / Close[n] * 100
    
    Args:
        data: Array de preços
        period: Período do ROC
        
    Returns:
        Array com ROC (%)
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if period <= 0 or period >= n:
        return result
    
    for i in range(period, n):
        if data[i - period] != 0:
            result[i] = ((data[i] - data[i - period]) / data[i - period]) * 100
        else:
            result[i] = 0.0
    
    return result


@jit(nopython=True, cache=True)
def momentum(data: np.ndarray, period: int = 10) -> np.ndarray:
    """
    Momentum (diferença de preço).
    Momentum = Close - Close[n]
    
    Args:
        data: Array de preços
        period: Período do Momentum
        
    Returns:
        Array com Momentum
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if period <= 0 or period >= n:
        return result
    
    for i in range(period, n):
        result[i] = data[i] - data[i - period]
    
    return result


# ============================================================================
# TENDÊNCIA
# ============================================================================

@jit(nopython=True, cache=True)
def macd_line(data: np.ndarray, fast: int = 12, slow: int = 26) -> np.ndarray:
    """
    MACD Line.
    MACD = EMA(fast) - EMA(slow)
    
    Args:
        data: Array de preços
        fast: Período da EMA rápida
        slow: Período da EMA lenta
        
    Returns:
        Array com MACD Line
    """
    ema_fast = ema(data, fast)
    ema_slow = ema(data, slow)
    return ema_fast - ema_slow


@jit(nopython=True, cache=True)
def macd_signal(data: np.ndarray, fast: int = 12, slow: int = 26, 
                signal: int = 9) -> np.ndarray:
    """
    MACD Signal Line.
    Signal = EMA(MACD, signal_period)
    
    Args:
        data: Array de preços
        fast: Período da EMA rápida
        slow: Período da EMA lenta
        signal: Período da linha de sinal
        
    Returns:
        Array com MACD Signal
    """
    macd = macd_line(data, fast, slow)
    return ema(macd, signal)


@jit(nopython=True, cache=True)
def macd_histogram(data: np.ndarray, fast: int = 12, slow: int = 26,
                   signal: int = 9) -> np.ndarray:
    """
    MACD Histogram.
    Histogram = MACD - Signal
    
    Args:
        data: Array de preços
        fast: Período da EMA rápida
        slow: Período da EMA lenta
        signal: Período da linha de sinal
        
    Returns:
        Array com MACD Histogram
    """
    macd = macd_line(data, fast, slow)
    sig = macd_signal(data, fast, slow, signal)
    return macd - sig


@jit(nopython=True, cache=True)
def adx(high: np.ndarray, low: np.ndarray, close: np.ndarray,
        period: int = 14) -> np.ndarray:
    """
    Average Directional Index (ADX).
    Mede força da tendência (não direção).
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        period: Período do ADX
        
    Returns:
        Array com ADX (0-100)
    """
    n = len(close)
    result = np.full(n, np.nan)
    
    if period <= 0 or period >= n:
        return result
    
    # True Range
    tr = np.zeros(n)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        hl = high[i] - low[i]
        hc = abs(high[i] - close[i - 1])
        lc = abs(low[i] - close[i - 1])
        tr[i] = max(hl, hc, lc)
    
    # +DM e -DM
    plus_dm = np.zeros(n)
    minus_dm = np.zeros(n)
    for i in range(1, n):
        up_move = high[i] - high[i - 1]
        down_move = low[i - 1] - low[i]
        
        if up_move > down_move and up_move > 0:
            plus_dm[i] = up_move
        if down_move > up_move and down_move > 0:
            minus_dm[i] = down_move
    
    # Smooth TR, +DM, -DM
    atr = np.zeros(n)
    smooth_plus_dm = np.zeros(n)
    smooth_minus_dm = np.zeros(n)
    
    # Primeira soma
    for i in range(period):
        atr[period - 1] += tr[i]
        smooth_plus_dm[period - 1] += plus_dm[i]
        smooth_minus_dm[period - 1] += minus_dm[i]
    
    # Wilder smoothing
    for i in range(period, n):
        atr[i] = atr[i - 1] - (atr[i - 1] / period) + tr[i]
        smooth_plus_dm[i] = smooth_plus_dm[i - 1] - (smooth_plus_dm[i - 1] / period) + plus_dm[i]
        smooth_minus_dm[i] = smooth_minus_dm[i - 1] - (smooth_minus_dm[i - 1] / period) + minus_dm[i]
    
    # +DI e -DI
    plus_di = np.zeros(n)
    minus_di = np.zeros(n)
    dx = np.zeros(n)
    
    for i in range(period - 1, n):
        if atr[i] > 0:
            plus_di[i] = (smooth_plus_dm[i] / atr[i]) * 100
            minus_di[i] = (smooth_minus_dm[i] / atr[i]) * 100
        
        di_sum = plus_di[i] + minus_di[i]
        if di_sum > 0:
            dx[i] = (abs(plus_di[i] - minus_di[i]) / di_sum) * 100
    
    # ADX = EMA(DX)
    adx_vals = ema(dx, period)
    return adx_vals


@jit(nopython=True, cache=True)
def aroon_up(high: np.ndarray, period: int = 25) -> np.ndarray:
    """
    Aroon Up.
    Aroon Up = ((period - days since highest high) / period) * 100
    
    Args:
        high: Array de preços máximos
        period: Período do Aroon
        
    Returns:
        Array com Aroon Up (0-100)
    """
    n = len(high)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    for i in range(period, n):
        highest_idx = 0
        highest_val = high[i - period]
        for j in range(1, period + 1):
            if high[i - period + j] >= highest_val:
                highest_val = high[i - period + j]
                highest_idx = j
        
        result[i] = (highest_idx / period) * 100
    
    return result


@jit(nopython=True, cache=True)
def aroon_down(low: np.ndarray, period: int = 25) -> np.ndarray:
    """
    Aroon Down.
    Aroon Down = ((period - days since lowest low) / period) * 100
    
    Args:
        low: Array de preços mínimos
        period: Período do Aroon
        
    Returns:
        Array com Aroon Down (0-100)
    """
    n = len(low)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    for i in range(period, n):
        lowest_idx = 0
        lowest_val = low[i - period]
        for j in range(1, period + 1):
            if low[i - period + j] <= lowest_val:
                lowest_val = low[i - period + j]
                lowest_idx = j
        
        result[i] = (lowest_idx / period) * 100
    
    return result


@jit(nopython=True, cache=True)
def aroon_oscillator(high: np.ndarray, low: np.ndarray, period: int = 25) -> np.ndarray:
    """
    Aroon Oscillator.
    Aroon Oscillator = Aroon Up - Aroon Down
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        period: Período do Aroon
        
    Returns:
        Array com Aroon Oscillator (-100 a 100)
    """
    up = aroon_up(high, period)
    down = aroon_down(low, period)
    return up - down


# ============================================================================
# VOLATILIDADE
# ============================================================================

@jit(nopython=True, cache=True)
def atr(high: np.ndarray, low: np.ndarray, close: np.ndarray,
        period: int = 14) -> np.ndarray:
    """
    Average True Range (ATR).
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        period: Período do ATR
        
    Returns:
        Array com ATR
    """
    n = len(close)
    result = np.full(n, np.nan)
    
    if period <= 0 or period >= n:
        return result
    
    # True Range
    tr = np.zeros(n)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        hl = high[i] - low[i]
        hc = abs(high[i] - close[i - 1])
        lc = abs(low[i] - close[i - 1])
        tr[i] = max(hl, hc, lc)
    
    # Primeira ATR é SMA
    atr_sum = 0.0
    for i in range(period):
        atr_sum += tr[i]
    result[period - 1] = atr_sum / period
    
    # Wilder smoothing
    for i in range(period, n):
        result[i] = (result[i - 1] * (period - 1) + tr[i]) / period
    
    return result


@jit(nopython=True, cache=True)
def bollinger_upper(data: np.ndarray, period: int = 20, std_dev: float = 2.0) -> np.ndarray:
    """
    Bollinger Band Superior.
    Upper = SMA + (std_dev * Standard Deviation)
    
    Args:
        data: Array de preços
        period: Período da média
        std_dev: Número de desvios padrão
        
    Returns:
        Array com banda superior
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    sma_vals = sma(data, period)
    
    for i in range(period - 1, n):
        std = 0.0
        for j in range(i - period + 1, i + 1):
            std += (data[j] - sma_vals[i]) ** 2
        std = np.sqrt(std / period)
        result[i] = sma_vals[i] + (std_dev * std)
    
    return result


@jit(nopython=True, cache=True)
def bollinger_lower(data: np.ndarray, period: int = 20, std_dev: float = 2.0) -> np.ndarray:
    """
    Bollinger Band Inferior.
    Lower = SMA - (std_dev * Standard Deviation)
    
    Args:
        data: Array de preços
        period: Período da média
        std_dev: Número de desvios padrão
        
    Returns:
        Array com banda inferior
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    sma_vals = sma(data, period)
    
    for i in range(period - 1, n):
        std = 0.0
        for j in range(i - period + 1, i + 1):
            std += (data[j] - sma_vals[i]) ** 2
        std = np.sqrt(std / period)
        result[i] = sma_vals[i] - (std_dev * std)
    
    return result


@jit(nopython=True, cache=True)
def bollinger_width(data: np.ndarray, period: int = 20, std_dev: float = 2.0) -> np.ndarray:
    """
    Bollinger Band Width.
    Width = (Upper - Lower) / Middle * 100
    
    Args:
        data: Array de preços
        period: Período da média
        std_dev: Número de desvios padrão
        
    Returns:
        Array com largura da banda (%)
    """
    upper = bollinger_upper(data, period, std_dev)
    lower = bollinger_lower(data, period, std_dev)
    middle = sma(data, period)
    
    n = len(data)
    result = np.full(n, np.nan)
    
    for i in range(n):
        if not np.isnan(middle[i]) and middle[i] != 0:
            result[i] = ((upper[i] - lower[i]) / middle[i]) * 100
    
    return result


@jit(nopython=True, cache=True)
def bollinger_pctb(data: np.ndarray, period: int = 20, std_dev: float = 2.0) -> np.ndarray:
    """
    Bollinger %B.
    %B = (Close - Lower) / (Upper - Lower)
    
    Args:
        data: Array de preços
        period: Período da média
        std_dev: Número de desvios padrão
        
    Returns:
        Array com %B (0-1, pode ultrapassar)
    """
    upper = bollinger_upper(data, period, std_dev)
    lower = bollinger_lower(data, period, std_dev)
    
    n = len(data)
    result = np.full(n, np.nan)
    
    for i in range(n):
        diff = upper[i] - lower[i]
        if not np.isnan(diff) and diff != 0:
            result[i] = (data[i] - lower[i]) / diff
    
    return result


@jit(nopython=True, cache=True)
def keltner_upper(high: np.ndarray, low: np.ndarray, close: np.ndarray,
                  period: int = 20, atr_mult: float = 2.0) -> np.ndarray:
    """
    Keltner Channel Superior.
    Upper = EMA + (ATR * multiplier)
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        period: Período da EMA
        atr_mult: Multiplicador do ATR
        
    Returns:
        Array com canal superior
    """
    ema_vals = ema(close, period)
    atr_vals = atr(high, low, close, period)
    return ema_vals + (atr_mult * atr_vals)


@jit(nopython=True, cache=True)
def keltner_lower(high: np.ndarray, low: np.ndarray, close: np.ndarray,
                  period: int = 20, atr_mult: float = 2.0) -> np.ndarray:
    """
    Keltner Channel Inferior.
    Lower = EMA - (ATR * multiplier)
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        period: Período da EMA
        atr_mult: Multiplicador do ATR
        
    Returns:
        Array com canal inferior
    """
    ema_vals = ema(close, period)
    atr_vals = atr(high, low, close, period)
    return ema_vals - (atr_mult * atr_vals)


# ============================================================================
# VOLUME
# ============================================================================

@jit(nopython=True, cache=True)
def obv(close: np.ndarray, volume: np.ndarray) -> np.ndarray:
    """
    On-Balance Volume (OBV).
    
    Args:
        close: Array de preços de fechamento
        volume: Array de volume
        
    Returns:
        Array com OBV
    """
    n = len(close)
    result = np.zeros(n)
    result[0] = volume[0]
    
    for i in range(1, n):
        if close[i] > close[i - 1]:
            result[i] = result[i - 1] + volume[i]
        elif close[i] < close[i - 1]:
            result[i] = result[i - 1] - volume[i]
        else:
            result[i] = result[i - 1]
    
    return result


@jit(nopython=True, cache=True)
def mfi(high: np.ndarray, low: np.ndarray, close: np.ndarray,
        volume: np.ndarray, period: int = 14) -> np.ndarray:
    """
    Money Flow Index (MFI).
    RSI ponderado por volume.
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        volume: Array de volume
        period: Período do MFI
        
    Returns:
        Array com MFI (0-100)
    """
    n = len(close)
    result = np.full(n, np.nan)
    
    if period <= 0 or period >= n:
        return result
    
    # Typical Price
    tp = (high + low + close) / 3
    
    # Raw Money Flow
    raw_mf = tp * volume
    
    # Positive/Negative Money Flow
    pos_mf = np.zeros(n)
    neg_mf = np.zeros(n)
    
    for i in range(1, n):
        if tp[i] > tp[i - 1]:
            pos_mf[i] = raw_mf[i]
        elif tp[i] < tp[i - 1]:
            neg_mf[i] = raw_mf[i]
    
    for i in range(period, n):
        pos_sum = 0.0
        neg_sum = 0.0
        for j in range(i - period + 1, i + 1):
            pos_sum += pos_mf[j]
            neg_sum += neg_mf[j]
        
        if neg_sum > 0:
            mf_ratio = pos_sum / neg_sum
            result[i] = 100 - (100 / (1 + mf_ratio))
        else:
            result[i] = 100.0
    
    return result


@jit(nopython=True, cache=True)
def vwap(high: np.ndarray, low: np.ndarray, close: np.ndarray,
         volume: np.ndarray) -> np.ndarray:
    """
    Volume Weighted Average Price (VWAP).
    VWAP = Σ(Typical Price * Volume) / Σ(Volume)
    
    Nota: Esta é uma versão cumulativa (desde o início dos dados).
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        volume: Array de volume
        
    Returns:
        Array com VWAP
    """
    n = len(close)
    result = np.zeros(n)
    
    tp = (high + low + close) / 3
    
    cumulative_tp_vol = 0.0
    cumulative_vol = 0.0
    
    for i in range(n):
        cumulative_tp_vol += tp[i] * volume[i]
        cumulative_vol += volume[i]
        
        if cumulative_vol > 0:
            result[i] = cumulative_tp_vol / cumulative_vol
        else:
            result[i] = tp[i]
    
    return result


@jit(nopython=True, cache=True)
def ad_line(high: np.ndarray, low: np.ndarray, close: np.ndarray,
            volume: np.ndarray) -> np.ndarray:
    """
    Accumulation/Distribution Line.
    AD = Σ(CLV * Volume) onde CLV = ((Close - Low) - (High - Close)) / (High - Low)
    
    Args:
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        volume: Array de volume
        
    Returns:
        Array com A/D Line
    """
    n = len(close)
    result = np.zeros(n)
    
    for i in range(n):
        hl_diff = high[i] - low[i]
        if hl_diff > 0:
            clv = ((close[i] - low[i]) - (high[i] - close[i])) / hl_diff
        else:
            clv = 0.0
        
        mf = clv * volume[i]
        
        if i == 0:
            result[i] = mf
        else:
            result[i] = result[i - 1] + mf
    
    return result


# ============================================================================
# PRICE ACTION
# ============================================================================

@jit(nopython=True, cache=True)
def highest_high(high: np.ndarray, period: int) -> np.ndarray:
    """
    Highest High em período.
    
    Args:
        high: Array de preços máximos
        period: Período de lookback
        
    Returns:
        Array com máximo do período
    """
    n = len(high)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    for i in range(period - 1, n):
        max_val = high[i]
        for j in range(i - period + 1, i):
            if high[j] > max_val:
                max_val = high[j]
        result[i] = max_val
    
    return result


@jit(nopython=True, cache=True)
def lowest_low(low: np.ndarray, period: int) -> np.ndarray:
    """
    Lowest Low em período.
    
    Args:
        low: Array de preços mínimos
        period: Período de lookback
        
    Returns:
        Array com mínimo do período
    """
    n = len(low)
    result = np.full(n, np.nan)
    
    if period <= 0 or period > n:
        return result
    
    for i in range(period - 1, n):
        min_val = low[i]
        for j in range(i - period + 1, i):
            if low[j] < min_val:
                min_val = low[j]
        result[i] = min_val
    
    return result


@jit(nopython=True, cache=True)
def is_higher_high(high: np.ndarray, period: int = 1) -> np.ndarray:
    """
    Detecta Higher High.
    
    Args:
        high: Array de preços máximos
        period: Período de comparação
        
    Returns:
        Array booleano (True = Higher High)
    """
    n = len(high)
    result = np.zeros(n, dtype=np.bool_)
    
    for i in range(period, n):
        if high[i] > high[i - period]:
            result[i] = True
    
    return result


@jit(nopython=True, cache=True)
def is_lower_low(low: np.ndarray, period: int = 1) -> np.ndarray:
    """
    Detecta Lower Low.
    
    Args:
        low: Array de preços mínimos
        period: Período de comparação
        
    Returns:
        Array booleano (True = Lower Low)
    """
    n = len(low)
    result = np.zeros(n, dtype=np.bool_)
    
    for i in range(period, n):
        if low[i] < low[i - period]:
            result[i] = True
    
    return result


@jit(nopython=True, cache=True)
def is_bullish_candle(open_: np.ndarray, close: np.ndarray) -> np.ndarray:
    """
    Detecta candle de alta (close > open).
    
    Args:
        open_: Array de preços de abertura
        close: Array de preços de fechamento
        
    Returns:
        Array booleano
    """
    return close > open_


@jit(nopython=True, cache=True)
def is_bearish_candle(open_: np.ndarray, close: np.ndarray) -> np.ndarray:
    """
    Detecta candle de baixa (close < open).
    
    Args:
        open_: Array de preços de abertura
        close: Array de preços de fechamento
        
    Returns:
        Array booleano
    """
    return close < open_


@jit(nopython=True, cache=True)
def is_doji(open_: np.ndarray, high: np.ndarray, low: np.ndarray, 
            close: np.ndarray, threshold: float = 0.1) -> np.ndarray:
    """
    Detecta padrão Doji (corpo muito pequeno).
    
    Args:
        open_: Array de preços de abertura
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        threshold: Limiar de tamanho do corpo (0-1)
        
    Returns:
        Array booleano
    """
    n = len(close)
    result = np.zeros(n, dtype=np.bool_)
    
    for i in range(n):
        body = abs(close[i] - open_[i])
        range_ = high[i] - low[i]
        
        if range_ > 0 and (body / range_) < threshold:
            result[i] = True
    
    return result


@jit(nopython=True, cache=True)
def is_hammer(open_: np.ndarray, high: np.ndarray, low: np.ndarray,
              close: np.ndarray, body_ratio: float = 0.3,
              shadow_ratio: float = 2.0) -> np.ndarray:
    """
    Detecta padrão Hammer.
    Corpo pequeno no topo, sombra inferior longa.
    
    Args:
        open_: Array de preços de abertura
        high: Array de preços máximos
        low: Array de preços mínimos
        close: Array de preços de fechamento
        body_ratio: Ratio máximo do corpo vs range
        shadow_ratio: Ratio mínimo da sombra inferior vs corpo
        
    Returns:
        Array booleano
    """
    n = len(close)
    result = np.zeros(n, dtype=np.bool_)
    
    for i in range(n):
        body = abs(close[i] - open_[i])
        range_ = high[i] - low[i]
        upper_shadow = high[i] - max(open_[i], close[i])
        lower_shadow = min(open_[i], close[i]) - low[i]
        
        if range_ > 0 and body > 0:
            body_pct = body / range_
            lower_shadow_body_ratio = lower_shadow / body if body > 0 else 0
            upper_shadow_body_ratio = upper_shadow / body if body > 0 else 0
            
            if (body_pct < body_ratio and 
                lower_shadow_body_ratio >= shadow_ratio and
                upper_shadow_body_ratio < 0.5):
                result[i] = True
    
    return result


@jit(nopython=True, cache=True)
def shift(data: np.ndarray, periods: int) -> np.ndarray:
    """
    Desloca série temporal.
    
    Args:
        data: Array de dados
        periods: Número de períodos (positivo = passado)
        
    Returns:
        Array deslocado (NaN no início)
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if periods >= n or periods < 0:
        return result
    
    for i in range(periods, n):
        result[i] = data[i - periods]
    
    return result


@jit(nopython=True, cache=True)
def diff(data: np.ndarray, periods: int = 1) -> np.ndarray:
    """
    Diferença entre valores.
    
    Args:
        data: Array de dados
        periods: Número de períodos
        
    Returns:
        Array com diferenças
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if periods >= n or periods <= 0:
        return result
    
    for i in range(periods, n):
        result[i] = data[i] - data[i - periods]
    
    return result


@jit(nopython=True, cache=True)
def pct_change(data: np.ndarray, periods: int = 1) -> np.ndarray:
    """
    Variação percentual.
    
    Args:
        data: Array de dados
        periods: Número de períodos
        
    Returns:
        Array com variação percentual
    """
    n = len(data)
    result = np.full(n, np.nan)
    
    if periods >= n or periods <= 0:
        return result
    
    for i in range(periods, n):
        if data[i - periods] != 0:
            result[i] = (data[i] - data[i - periods]) / data[i - periods]
        else:
            result[i] = 0.0
    
    return result


# ============================================================================
# DICIONÁRIO DE INDICADORES (para uso no toolbox)
# ============================================================================

INDICATOR_FUNCTIONS = {
    # Médias Móveis
    'sma': sma,
    'ema': ema,
    'wma': wma,
    'dema': dema,
    'tema': tema,
    
    # Momentum
    'rsi': rsi,
    'stochastic_k': stochastic_k,
    'stochastic_d': stochastic_d,
    'cci': cci,
    'williams_r': williams_r,
    'roc': roc,
    'momentum': momentum,
    
    # Tendência
    'macd_line': macd_line,
    'macd_signal': macd_signal,
    'macd_histogram': macd_histogram,
    'adx': adx,
    'aroon_up': aroon_up,
    'aroon_down': aroon_down,
    'aroon_oscillator': aroon_oscillator,
    
    # Volatilidade
    'atr': atr,
    'bollinger_upper': bollinger_upper,
    'bollinger_lower': bollinger_lower,
    'bollinger_width': bollinger_width,
    'bollinger_pctb': bollinger_pctb,
    'keltner_upper': keltner_upper,
    'keltner_lower': keltner_lower,
    
    # Volume
    'obv': obv,
    'mfi': mfi,
    'vwap': vwap,
    'ad_line': ad_line,
    
    # Price Action
    'highest_high': highest_high,
    'lowest_low': lowest_low,
    'is_higher_high': is_higher_high,
    'is_lower_low': is_lower_low,
    'is_bullish_candle': is_bullish_candle,
    'is_bearish_candle': is_bearish_candle,
    'is_doji': is_doji,
    'is_hammer': is_hammer,
    
    # Série Temporal
    'shift': shift,
    'diff': diff,
    'pct_change': pct_change,
}


def get_indicator_functions() -> dict:
    """Retorna dicionário de funções de indicadores."""
    return INDICATOR_FUNCTIONS.copy()
