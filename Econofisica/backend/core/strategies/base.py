"""
Classe base para todas as estratégias de trading.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional
import pandas as pd
import numpy as np


_VALID_ACTIONS = {"buy", "sell", "hold"}


@dataclass
class Signal:
    """Resultado de uma estratégia."""
    action: str              # "buy" | "sell" | "hold"
    confidence: float = 0.0  # 0.0 a 1.0
    reason: str = ""
    indicators: dict = field(default_factory=dict)  # valores de debug

    def __post_init__(self):
        if self.action not in _VALID_ACTIONS:
            self.action = "hold"
        self.confidence = max(0.0, min(1.0, float(self.confidence)))


@dataclass
class TradeScore:
    """Score probabilístico antes de cada trade."""
    action: str                      # "buy" | "sell" | "hold"
    p_win: float                     # Probabilidade calibrada [0.0, 1.0]
    feature_contributions: dict      # {"hurst": 0.12, "entropy": -0.05, ...}
    regime: str                      # "trending" | "mean_reverting" | "random"
    regime_confidence: float         # Confiança no regime [0.0, 1.0]
    indicators: dict                 # Valores brutos para debug
    reason: str = ""

    def to_signal(self) -> 'Signal':
        """Retrocompatibilidade: converte para Signal legado."""
        return Signal(
            action=self.action,
            confidence=self.p_win,
            reason=self.reason,
            indicators=self.indicators,
        )


class BaseStrategy(ABC):
    """Classe base para estratégias de econofísica."""

    DEFAULT_PARAMS: dict = {}

    def __init__(self, params: dict = None):
        self.params = {**self.DEFAULT_PARAMS, **(params or {})}

    @abstractmethod
    def compute(self, df: pd.DataFrame, macro_df: Optional[pd.DataFrame] = None) -> Signal:
        """
        Calcula o sinal de trading baseado nos dados OHLCV.

        Args:
            df: DataFrame operacional (ex: 15m)
            macro_df: DataFrame de tendência (ex: 4h) para filtro MTF.

        Returns:
            Signal com action ("buy", "sell", "hold"), confidence e reason.
        """
        ...

    def apply_mtf_filter(self, signal: Signal, macro_df: pd.DataFrame) -> Signal:
        """
        Aplica filtro Multi-Timeframe (MTF). 
        Só permite BUY se macro estiver em tendência de alta (Hurst > threshold).
        """
        if macro_df is None or macro_df.empty or not self.params.get("use_mtf"):
            return signal

        if signal.action == "hold":
            return signal

        # Calcula Hurst no macro
        h_win = self.params.get("hurst_window", 100)
        closes_macro = macro_df["close"].values
        h_macro = self.hurst_exponent(closes_macro[-min(len(closes_macro), h_win):])
        
        h_min = self.params.get("mtf_hurst_min", 0.60)
        
        # Filtro de Tendência Macro: 
        # Se macro está aleatório (H perto de 0.5), bloqueia entradas de tendência.
        if h_macro < h_min:
            return Signal(action="hold", reason=f"Filtro MTF: Macro H={h_macro:.2f} < {h_min} (Sem tendência clara)", confidence=0.0)

        # Filtro de Direção (Opcional: Kalman Macro)
        if self.params.get("mtf_kalman_confirm"):
            q, r = self.params.get("process_noise", 0.001), self.params.get("measurement_noise", 0.1)
            xs, _ = self.kalman_filter(closes_macro, q, r)
            fair_macro = xs[-1]
            curr_price = macro_df["close"].iloc[-1]
            
            if signal.action == "buy" and curr_price < fair_macro:
                return Signal(action="hold", reason="Filtro MTF: Preço abaixo do justo no Macro", confidence=0.0)
            if signal.action == "sell" and curr_price > fair_macro:
                return Signal(action="hold", reason="Filtro MTF: Preço acima do justo no Macro", confidence=0.0)

        return signal

    def validate_df(self, df: pd.DataFrame, min_rows: int = 50) -> bool:
        """Valida se o DataFrame tem dados suficientes."""
        required_cols = {"open", "high", "low", "close", "volume"}
        if not required_cols.issubset(df.columns):
            return False
        return len(df) >= min_rows

    # ── Utilitários de análise ────────────────────────────────────────────

    @staticmethod
    def kalman_filter(prices: np.ndarray, Q: float, R: float):
        """
        Filtro de Kalman 1D para estimar o preço justo.

        Modelo:
          Estado: x_k = x_{k-1} + w,  w ~ N(0, Q)
          Obs:    z_k = x_k + v,       v ~ N(0, R)

        Returns:
            xs: array de estados estimados (preço justo)
            Ps: array de covariâncias do erro
        """
        n = len(prices)
        x = float(prices[0])
        P = 1.0
        xs = np.zeros(n)
        Ps = np.zeros(n)

        for i in range(n):
            # Predição
            x_pred = x
            P_pred = P + Q
            # Atualização
            K = P_pred / (P_pred + R)
            x = x_pred + K * (prices[i] - x_pred)
            P = (1.0 - K) * P_pred
            xs[i] = x
            Ps[i] = P

        return xs, Ps

    @staticmethod
    def hurst_exponent(ts: np.ndarray) -> float:
        """
        Calcula o expoente de Hurst via análise R/S.

        H > 0.6 → mercado em tendência (persistente)
        H < 0.4 → mercado mean-reverting (antipersistente)
        0.4 ≤ H ≤ 0.6 → caminhada aleatória
        """
        if len(ts) < 20:
            return 0.5

        lags = [2, 4, 8, 16, 32]
        lags = [l for l in lags if l < len(ts)]
        if len(lags) < 3:
            return 0.5

        rs_vals = []
        for lag in lags:
            # CRIT-02 fix: use most recent `lag` points, not the first ones.
            # Old code (ts[:lag]) made Hurst insensitive to recent data.
            sub = ts[-lag:]
            mean = np.mean(sub)
            deviate = np.cumsum(sub - mean)
            R = np.max(deviate) - np.min(deviate)
            S = np.std(sub, ddof=1)
            if S > 0:
                rs_vals.append(R / S)
            else:
                rs_vals.append(np.nan)

        rs_vals = np.array(rs_vals)
        valid = ~np.isnan(rs_vals) & (rs_vals > 0)
        if valid.sum() < 2:
            return 0.5

        log_lags = np.log(np.array(lags)[valid])
        log_rs = np.log(rs_vals[valid])
        poly = np.polyfit(log_lags, log_rs, 1)
        # Cap at 0.95 (not 1.0) to avoid numerical saturation. Hurst=1.0 was
        # showing up frequently in trades that became forensic losses
        # (2026-05-15): the R/S regression slope clipping to 1.0 inflated
        # f_hurst = (H-0.5)*2 = +1.0 in the scorer, saturating the logit
        # and producing false p_win ≈ 0.95 confidence.
        return float(np.clip(poly[0], 0.0, 0.95))

    @staticmethod
    def rolling_hurst(prices: np.ndarray, window: int) -> np.ndarray:
        """Hurst exponent em janela deslizante."""
        H = np.full(len(prices), np.nan)
        for i in range(window, len(prices)):
            H[i] = BaseStrategy.hurst_exponent(prices[i - window:i])
        return H

    @staticmethod
    def shannon_entropy(returns: np.ndarray, bins: int = 20) -> float:
        """
        Entropia de Shannon dos retornos (normalizada).

        Alta entropia → distribuição uniforme → mercado mais aleatório
        Baixa entropia → distribuição concentrada → estrutura clara
        """
        if len(returns) < 10:
            return 1.0
        # CRIT-03 fix: density=True returns densities (can be >1), not probabilities.
        # Shannon entropy formula needs probabilities that sum to 1.
        hist, _ = np.histogram(returns, bins=bins, density=False)
        total = hist.sum()
        if total == 0:
            return 1.0
        probs = hist / total
        probs = probs[probs > 0]
        max_entropy = np.log(bins)
        if max_entropy == 0:
            return 1.0
        entropy = -np.sum(probs * np.log(probs))
        return float(np.clip(entropy / max_entropy, 0.0, 1.0))

    @staticmethod
    def rolling_entropy(returns: np.ndarray, window: int, bins: int = 15) -> np.ndarray:
        """Entropia de Shannon em janela deslizante."""
        E = np.full(len(returns), np.nan)
        for i in range(window, len(returns)):
            E[i] = BaseStrategy.shannon_entropy(returns[i - window:i], bins)
        return E

    # ── Hull Moving Average ────────────────────────────────────────────────

    @staticmethod
    def _wma(data: np.ndarray, period: int) -> float:
        """Weighted Moving Average (pesos lineares crescentes)."""
        if len(data) < period:
            return float(np.mean(data))
        window = data[-period:]
        weights = np.arange(1, period + 1, dtype=float)
        return float(np.dot(window, weights) / weights.sum())

    @staticmethod
    def hull_moving_average(prices: np.ndarray, period: int) -> float:
        """
        Hull Moving Average (HMA) -- John Hull.

        HMA(n) = WMA(2*WMA(n/2) - WMA(n), sqrt(n))

        Lag minimo comparado a SMA/EMA. Mais responsivo a mudancas de preco.

        Args:
            prices: Array de precos de fechamento
            period: Periodo do HMA (10-100)

        Returns:
            Valor do HMA no ultimo ponto
        """
        n = len(prices)
        half_period = max(2, period // 2)
        sqrt_period = max(2, int(np.sqrt(period)))

        if n < period + sqrt_period:
            return float(np.mean(prices[-min(period, n):]))

        # Calcula WMA(n/2) e WMA(n) para cada ponto na janela sqrt_period
        hull_series = np.zeros(sqrt_period)
        for i in range(sqrt_period):
            idx = n - sqrt_period + i
            window_full = prices[:idx + 1]
            wma_half = BaseStrategy._wma(window_full, half_period)
            wma_full = BaseStrategy._wma(window_full, period)
            hull_series[i] = 2.0 * wma_half - wma_full

        # WMA final sobre a hull series
        weights = np.arange(1, sqrt_period + 1, dtype=float)
        return float(np.dot(hull_series, weights) / weights.sum())
