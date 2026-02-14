"""
Technical Indicators Implementation
Implementa todos os indicadores técnicos suportados
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Any, Tuple
import logging

logger = logging.getLogger(__name__)


def calculate_sma(close: np.ndarray, period: int = 20) -> np.ndarray:
    """Simple Moving Average"""
    df = pd.DataFrame({"close": close})
    sma = df["close"].rolling(window=period).mean().bfill().values
    return sma


def calculate_ema(close: np.ndarray, period: int = 12) -> np.ndarray:
    """Exponential Moving Average"""
    df = pd.DataFrame({"close": close})
    ema = df["close"].ewm(span=period, adjust=False).mean().bfill().values
    return ema


def calculate_rsi(close: np.ndarray, period: int = 14) -> np.ndarray:
    """Relative Strength Index"""
    df = pd.DataFrame({"close": close})
    delta = df["close"].diff()

    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()

    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    rsi = rsi.fillna(50).values  # Neutral RSI for NaN
    return rsi


def calculate_macd(
    close: np.ndarray,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """MACD (Moving Average Convergence Divergence)"""
    df = pd.DataFrame({"close": close})

    ema_fast = df["close"].ewm(span=fast, adjust=False).mean()
    ema_slow = df["close"].ewm(span=slow, adjust=False).mean()

    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line

    return (
        macd_line.fillna(0).values,
        signal_line.fillna(0).values,
        histogram.fillna(0).values
    )


def calculate_bollinger_bands(
    close: np.ndarray,
    period: int = 20,
    std_dev: float = 2.0
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bollinger Bands"""
    df = pd.DataFrame({"close": close})

    sma = df["close"].rolling(window=period).mean()
    std = df["close"].rolling(window=period).std()

    upper_band = sma + (std * std_dev)
    lower_band = sma - (std * std_dev)

    return (
        upper_band.bfill().values,
        sma.bfill().values,
        lower_band.bfill().values
    )


def calculate_atr(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 14
) -> np.ndarray:
    """Average True Range"""
    df = pd.DataFrame({"high": high, "low": low, "close": close})

    high_low = df["high"] - df["low"]
    high_close = np.abs(df["high"] - df["close"].shift())
    low_close = np.abs(df["low"] - df["close"].shift())

    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    atr = true_range.rolling(window=period).mean()

    return atr.bfill().values


def calculate_stochastic(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    k_period: int = 14,
    d_period: int = 3
) -> Tuple[np.ndarray, np.ndarray]:
    """Stochastic Oscillator"""
    df = pd.DataFrame({"high": high, "low": low, "close": close})

    lowest_low = df["low"].rolling(window=k_period).min()
    highest_high = df["high"].rolling(window=k_period).max()

    k = 100 * (df["close"] - lowest_low) / (highest_high - lowest_low)
    d = k.rolling(window=d_period).mean()

    return (
        k.fillna(50).values,  # Neutral for NaN
        d.fillna(50).values
    )


def calculate_adx(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 14
) -> np.ndarray:
    """Average Directional Index"""
    df = pd.DataFrame({"high": high, "low": low, "close": close})

    # Calculate +DM and -DM
    up_move = df["high"].diff()
    down_move = -df["low"].diff()

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0)

    # Calculate ATR
    atr = calculate_atr(high, low, close, period)

    # Calculate +DI and -DI
    plus_di = 100 * pd.Series(plus_dm).rolling(window=period).mean() / atr
    minus_di = 100 * pd.Series(minus_dm).rolling(window=period).mean() / atr

    # Calculate DX
    dx = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di)

    # Calculate ADX
    adx = pd.Series(dx).rolling(window=period).mean()

    return adx.fillna(0).values


def calculate_cci(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 20
) -> np.ndarray:
    """Commodity Channel Index"""
    df = pd.DataFrame({"high": high, "low": low, "close": close})

    typical_price = (df["high"] + df["low"] + df["close"]) / 3
    sma_tp = typical_price.rolling(window=period).mean()
    mean_deviation = typical_price.rolling(window=period).apply(
        lambda x: np.abs(x - x.mean()).mean()
    )

    cci = (typical_price - sma_tp) / (0.015 * mean_deviation)

    return cci.fillna(0).values


def calculate_obv(close: np.ndarray, volume: np.ndarray) -> np.ndarray:
    """On Balance Volume"""
    df = pd.DataFrame({"close": close, "volume": volume})

    obv = np.where(
        df["close"] > df["close"].shift(),
        df["volume"],
        np.where(
            df["close"] < df["close"].shift(),
            -df["volume"],
            0
        )
    )

    obv = pd.Series(obv).cumsum()

    return obv.fillna(0).values


def calculate_vwap(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray
) -> np.ndarray:
    """Volume Weighted Average Price"""
    df = pd.DataFrame({"high": high, "low": low, "close": close, "volume": volume})

    typical_price = (df["high"] + df["low"] + df["close"]) / 3
    vwap = (typical_price * df["volume"]).cumsum() / df["volume"].cumsum()

    return vwap.bfill().values


def calculate_mfi(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
    period: int = 14
) -> np.ndarray:
    """Money Flow Index"""
    df = pd.DataFrame({"high": high, "low": low, "close": close, "volume": volume})

    typical_price = (df["high"] + df["low"] + df["close"]) / 3
    money_flow = typical_price * df["volume"]

    positive_flow = money_flow.where(typical_price > typical_price.shift(), 0)
    negative_flow = money_flow.where(typical_price < typical_price.shift(), 0)

    positive_mf = positive_flow.rolling(window=period).sum()
    negative_mf = negative_flow.rolling(window=period).sum()

    mfi = 100 - (100 / (1 + positive_mf / negative_mf))

    return mfi.fillna(50).values


def calculate_williams_r(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 14
) -> np.ndarray:
    """Williams %R"""
    df = pd.DataFrame({"high": high, "low": low, "close": close})

    highest_high = df["high"].rolling(window=period).max()
    lowest_low = df["low"].rolling(window=period).min()

    williams_r = -100 * (highest_high - df["close"]) / (highest_high - lowest_low)

    return williams_r.fillna(-50).values


def calculate_roc(close: np.ndarray, period: int = 12) -> np.ndarray:
    """Rate of Change"""
    df = pd.DataFrame({"close": close})

    roc = 100 * (df["close"] - df["close"].shift(period)) / df["close"].shift(period)

    return roc.fillna(0).values


def calculate_trix(close: np.ndarray, period: int = 15) -> np.ndarray:
    """TRIX - Triple Exponential Average"""
    df = pd.DataFrame({"close": close})

    ema1 = df["close"].ewm(span=period, adjust=False).mean()
    ema2 = ema1.ewm(span=period, adjust=False).mean()
    ema3 = ema2.ewm(span=period, adjust=False).mean()

    trix = 100 * (ema3 - ema3.shift()) / ema3.shift()

    return trix.fillna(0).values


def calculate_dema(close: np.ndarray, period: int = 21) -> np.ndarray:
    """Double Exponential Moving Average"""
    df = pd.DataFrame({"close": close})

    ema = df["close"].ewm(span=period, adjust=False).mean()
    ema_ema = ema.ewm(span=period, adjust=False).mean()

    dema = 2 * ema - ema_ema

    return dema.bfill().values


def calculate_tema(close: np.ndarray, period: int = 21) -> np.ndarray:
    """Triple Exponential Moving Average"""
    df = pd.DataFrame({"close": close})

    ema1 = df["close"].ewm(span=period, adjust=False).mean()
    ema2 = ema1.ewm(span=period, adjust=False).mean()
    ema3 = ema2.ewm(span=period, adjust=False).mean()

    tema = 3 * ema1 - 3 * ema2 + ema3

    return tema.bfill().values


def calculate_keltner(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 20,
    multiplier: float = 2.0
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Keltner Channels"""
    df = pd.DataFrame({"high": high, "low": low, "close": close})

    ema = df["close"].ewm(span=period, adjust=False).mean()
    atr = calculate_atr(high, low, close, period)

    upper = ema + multiplier * atr
    lower = ema - multiplier * atr

    return (
        upper,
        ema.bfill().values,
        lower
    )


def calculate_donchian(
    high: np.ndarray,
    low: np.ndarray,
    period: int = 20
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Donchian Channels"""
    df = pd.DataFrame({"high": high, "low": low})

    upper = df["high"].rolling(window=period).max()
    lower = df["low"].rolling(window=period).min()
    middle = (upper + lower) / 2

    return (
        upper.bfill().values,
        middle.bfill().values,
        lower.bfill().values
    )


def calculate_vortex(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 14
) -> Tuple[np.ndarray, np.ndarray]:
    """Vortex Indicator"""
    df = pd.DataFrame({"high": high, "low": low, "close": close})

    vm_plus = np.abs(df["high"] - df["low"].shift())
    vm_minus = np.abs(df["low"] - df["high"].shift())

    true_range = pd.concat([
        df["high"] - df["low"],
        np.abs(df["high"] - df["close"].shift()),
        np.abs(df["low"] - df["close"].shift())
    ], axis=1).max(axis=1)

    vi_plus = vm_plus.rolling(window=period).sum() / true_range.rolling(window=period).sum()
    vi_minus = vm_minus.rolling(window=period).sum() / true_range.rolling(window=period).sum()

    return (
        vi_plus.fillna(1).values,
        vi_minus.fillna(1).values
    )


def calculate_aroon(
    high: np.ndarray,
    low: np.ndarray,
    period: int = 25
) -> Tuple[np.ndarray, np.ndarray]:
    """Aroon Indicator"""
    df = pd.DataFrame({"high": high, "low": low})

    def aroon_up(x):
        return ((period - x.argmax()) / period) * 100

    def aroon_down(x):
        return ((period - x.argmin()) / period) * 100

    aroon_up_values = df["high"].rolling(window=period + 1).apply(aroon_up, raw=True)
    aroon_down_values = df["low"].rolling(window=period + 1).apply(aroon_down, raw=True)

    return (
        aroon_up_values.fillna(50).values,
        aroon_down_values.fillna(50).values
    )


def calculate_psar(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    acceleration: float = 0.02,
    maximum: float = 0.2
) -> np.ndarray:
    """Parabolic SAR"""
    psar = np.zeros_like(close)
    bull = True
    af = acceleration
    hp = high[0]
    lp = low[0]
    psar[0] = close[0]

    for i in range(1, len(close)):
        psar[i] = psar[i-1] + af * (hp - psar[i-1]) if bull else psar[i-1] + af * (lp - psar[i-1])

        reverse = False

        if bull:
            if low[i] < psar[i]:
                bull = False
                reverse = True
                psar[i] = hp
                lp = low[i]
                af = acceleration
        else:
            if high[i] > psar[i]:
                bull = True
                reverse = True
                psar[i] = lp
                hp = high[i]
                af = acceleration

        if not reverse:
            if bull:
                if high[i] > hp:
                    hp = high[i]
                    af = min(af + acceleration, maximum)
                if low[i-1] < psar[i]:
                    psar[i] = low[i-1]
                if low[i-2] < psar[i]:
                    psar[i] = low[i-2]
            else:
                if low[i] < lp:
                    lp = low[i]
                    af = min(af + acceleration, maximum)
                if high[i-1] > psar[i]:
                    psar[i] = high[i-1]
                if high[i-2] > psar[i]:
                    psar[i] = high[i-2]

    return psar


def calculate_supertrend(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 10,
    multiplier: float = 3.0
) -> np.ndarray:
    """SuperTrend Indicator"""
    df = pd.DataFrame({"high": high, "low": low, "close": close})

    atr = calculate_atr(high, low, close, period)
    hl_avg = (df["high"] + df["low"]) / 2

    upper_band = hl_avg + multiplier * atr
    lower_band = hl_avg - multiplier * atr

    supertrend = pd.Series(index=df.index, dtype=float)
    direction = pd.Series(index=df.index, dtype=int)

    supertrend.iloc[0] = upper_band[0]
    direction.iloc[0] = 1

    for i in range(1, len(df)):
        if df["close"].iloc[i] > supertrend.iloc[i-1]:
            supertrend.iloc[i] = lower_band[i]
            direction.iloc[i] = 1
        elif df["close"].iloc[i] < supertrend.iloc[i-1]:
            supertrend.iloc[i] = upper_band[i]
            direction.iloc[i] = -1
        else:
            supertrend.iloc[i] = supertrend.iloc[i-1]
            direction.iloc[i] = direction.iloc[i-1]

    return supertrend.bfill().values


def calculate_ichimoku(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    conversion: int = 9,
    base: int = 26,
    lagging: int = 52
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Ichimoku Cloud"""
    df = pd.DataFrame({"high": high, "low": low, "close": close})

    # Conversion Line (Tenkan-sen)
    conv_high = df["high"].rolling(window=conversion).max()
    conv_low = df["low"].rolling(window=conversion).min()
    conversion_line = (conv_high + conv_low) / 2

    # Base Line (Kijun-sen)
    base_high = df["high"].rolling(window=base).max()
    base_low = df["low"].rolling(window=base).min()
    base_line = (base_high + base_low) / 2

    # Leading Span A (Senkou Span A)
    leading_span_a = ((conversion_line + base_line) / 2).shift(base)

    # Leading Span B (Senkou Span B)
    lag_high = df["high"].rolling(window=lagging).max()
    lag_low = df["low"].rolling(window=lagging).min()
    leading_span_b = ((lag_high + lag_low) / 2).shift(base)

    # Lagging Span (Chikou Span)
    lagging_span = df["close"].shift(-base)

    return (
        conversion_line.bfill().values,
        base_line.bfill().values,
        leading_span_a.bfill().values,
        leading_span_b.bfill().values,
        lagging_span.bfill().values
    )


def _expand_param_ranges(params: Dict[str, Any], param_ranges: Dict[str, bool]) -> List[Dict[str, Any]]:
    """
    Expande parâmetros que possuem ranges em múltiplas combinações

    Args:
        params: Dict com parâmetros (podem ser valores fixos ou ranges {min, max, step})
        param_ranges: Dict indicando quais parâmetros são ranges

    Returns:
        Lista de dicts com todas as combinações de parâmetros
    """
    if not param_ranges or not any(param_ranges.values()):
        return [params]

    # Separate range and fixed params
    range_params = {}
    fixed_params = {}

    for key, value in params.items():
        if param_ranges.get(key) and isinstance(value, dict):
            # It's a range
            min_val = value.get("min", value)
            max_val = value.get("max", value)
            step = value.get("step", 1)

            # Generate values in range
            if isinstance(min_val, float) or isinstance(step, float):
                values = np.arange(min_val, max_val + step/2, step)
            else:
                values = list(range(int(min_val), int(max_val) + 1, int(step)))

            range_params[key] = values
        else:
            # Fixed value
            fixed_params[key] = value if not isinstance(value, dict) else value.get("min", 20)

    if not range_params:
        return [fixed_params]

    # Generate all combinations
    import itertools

    keys = list(range_params.keys())
    values_lists = [range_params[k] for k in keys]

    combinations = []
    for values in itertools.product(*values_lists):
        combo = fixed_params.copy()
        for i, key in enumerate(keys):
            combo[key] = values[i]
        combinations.append(combo)

    return combinations


def create_features_from_indicators(
    data: Dict[str, np.ndarray],
    indicators: List[Dict[str, Any]]
) -> Dict[str, np.ndarray]:
    """
    Cria features baseadas nos indicadores selecionados
    Suporta ranges de parâmetros (ex: period: {min:10, max:30, step:5})

    Args:
        data: Dict com keys open, high, low, close, volume
        indicators: Lista de indicadores selecionados com params

    Returns:
        Dict com features adicionais (ex: rsi_14, ema_12, etc.)
    """
    features = data.copy()

    close = data["close"]
    high = data.get("high", close)
    low = data.get("low", close)
    volume = data.get("volume", np.ones_like(close))
    open_prices = data.get("open", close)

    logger.info(f"Creating features from {len(indicators)} indicators...")

    for indicator in indicators:
        ind_type = indicator.get("type")
        params = indicator.get("params", {})
        param_ranges = indicator.get("paramRanges", {})

        # Expand parameters with ranges
        param_combinations = _expand_param_ranges(params, param_ranges)

        if len(param_combinations) > 1:
            logger.info(f"  Expanding {ind_type} to {len(param_combinations)} variations")

        for param_combo in param_combinations:
            try:
                if ind_type == "sma":
                    period = int(param_combo.get("period", 20))
                    features[f"sma_{period}"] = calculate_sma(close, period)

                elif ind_type == "ema":
                    period = int(param_combo.get("period", 12))
                    features[f"ema_{period}"] = calculate_ema(close, period)

                elif ind_type == "rsi":
                    period = int(param_combo.get("period", 14))
                    features[f"rsi_{period}"] = calculate_rsi(close, period)

                elif ind_type == "macd":
                    fast = int(param_combo.get("fast", 12))
                    slow = int(param_combo.get("slow", 26))
                    signal = int(param_combo.get("signal", 9))
                    macd_line, signal_line, histogram = calculate_macd(close, fast, slow, signal)
                    features[f"macd_{fast}_{slow}"] = macd_line
                    features[f"macd_signal_{signal}"] = signal_line
                    features[f"macd_hist"] = histogram

                elif ind_type == "bbands":
                    period = int(param_combo.get("period", 20))
                    std = float(param_combo.get("std", 2.0))
                    upper, middle, lower = calculate_bollinger_bands(close, period, std)
                    features[f"bb_upper_{period}"] = upper
                    features[f"bb_middle_{period}"] = middle
                    features[f"bb_lower_{period}"] = lower

                elif ind_type == "atr":
                    period = int(param_combo.get("period", 14))
                    features[f"atr_{period}"] = calculate_atr(high, low, close, period)

                elif ind_type == "stoch":
                    k_period = int(param_combo.get("k_period", 14))
                    d_period = int(param_combo.get("d_period", 3))
                    k, d = calculate_stochastic(high, low, close, k_period, d_period)
                    features[f"stoch_k_{k_period}"] = k
                    features[f"stoch_d_{d_period}"] = d

                elif ind_type == "adx":
                    period = int(param_combo.get("period", 14))
                    features[f"adx_{period}"] = calculate_adx(high, low, close, period)

                elif ind_type == "cci":
                    period = int(param_combo.get("period", 20))
                    features[f"cci_{period}"] = calculate_cci(high, low, close, period)

                elif ind_type == "obv":
                    features["obv"] = calculate_obv(close, volume)

                elif ind_type == "vwap":
                    features["vwap"] = calculate_vwap(high, low, close, volume)

                elif ind_type == "mfi":
                    period = int(param_combo.get("period", 14))
                    features[f"mfi_{period}"] = calculate_mfi(high, low, close, volume, period)

                elif ind_type == "williams_r":
                    period = int(param_combo.get("period", 14))
                    features[f"williams_r_{period}"] = calculate_williams_r(high, low, close, period)

                elif ind_type == "roc":
                    period = int(param_combo.get("period", 12))
                    features[f"roc_{period}"] = calculate_roc(close, period)

                elif ind_type == "trix":
                    period = int(param_combo.get("period", 15))
                    features[f"trix_{period}"] = calculate_trix(close, period)

                elif ind_type == "dema":
                    period = int(param_combo.get("period", 21))
                    features[f"dema_{period}"] = calculate_dema(close, period)

                elif ind_type == "tema":
                    period = int(param_combo.get("period", 21))
                    features[f"tema_{period}"] = calculate_tema(close, period)

                elif ind_type == "keltner":
                    period = int(param_combo.get("period", 20))
                    multiplier = float(param_combo.get("multiplier", 2.0))
                    upper, middle, lower = calculate_keltner(high, low, close, period, multiplier)
                    features[f"keltner_upper_{period}"] = upper
                    features[f"keltner_middle_{period}"] = middle
                    features[f"keltner_lower_{period}"] = lower

                elif ind_type == "donchian":
                    period = int(param_combo.get("period", 20))
                    upper, middle, lower = calculate_donchian(high, low, period)
                    features[f"donchian_upper_{period}"] = upper
                    features[f"donchian_middle_{period}"] = middle
                    features[f"donchian_lower_{period}"] = lower

                elif ind_type == "vortex":
                    period = int(param_combo.get("period", 14))
                    vi_plus, vi_minus = calculate_vortex(high, low, close, period)
                    features[f"vortex_plus_{period}"] = vi_plus
                    features[f"vortex_minus_{period}"] = vi_minus

                elif ind_type == "aroon":
                    period = int(param_combo.get("period", 25))
                    aroon_up, aroon_down = calculate_aroon(high, low, period)
                    features[f"aroon_up_{period}"] = aroon_up
                    features[f"aroon_down_{period}"] = aroon_down

                elif ind_type == "psar":
                    acceleration = float(param_combo.get("acceleration", 0.02))
                    maximum = float(param_combo.get("maximum", 0.2))
                    psar = calculate_psar(high, low, close, acceleration, maximum)
                    features[f"psar_{int(acceleration*100)}_{int(maximum*100)}"] = psar

                elif ind_type == "supertrend":
                    period = int(param_combo.get("period", 10))
                    multiplier = float(param_combo.get("multiplier", 3.0))
                    features[f"supertrend_{period}_{int(multiplier*10)}"] = calculate_supertrend(
                        high, low, close, period, multiplier
                    )

                elif ind_type == "ichimoku":
                    conversion = int(param_combo.get("conversion", 9))
                    base = int(param_combo.get("base", 26))
                    lagging = int(param_combo.get("lagging", 52))
                    conv, base_line, span_a, span_b, lag_span = calculate_ichimoku(
                        high, low, close, conversion, base, lagging
                    )
                    features[f"ichimoku_conversion_{conversion}"] = conv
                    features[f"ichimoku_base_{base}"] = base_line
                    features[f"ichimoku_span_a"] = span_a
                    features[f"ichimoku_span_b"] = span_b
                    features[f"ichimoku_lagging"] = lag_span

            except Exception as e:
                logger.error(f"✗ Failed to create features for {ind_type} with params {param_combo}: {e}")

        logger.info(f"✓ Created features for indicator: {ind_type}")

    logger.info(f"Total features created: {len(features)} (original: {len(data)})")
    return features
