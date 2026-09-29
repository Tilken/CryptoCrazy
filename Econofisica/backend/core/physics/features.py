"""
Features físicas avançadas para análise de mercado.

Complementa as features básicas do BaseStrategy (Hurst R/S, Kalman, Entropia).
Adiciona: DFA, Lévy Tail Index, Volatility Regime, Multi-Scale Hurst,
          Tsallis Entropy, Lyapunov Exponent, PSD Beta (ruído colorido).
          
Microestrutura (Tier 0):
  - Order Book Imbalance (OBI)
  - Trade Flow Imbalance (TFI)
  - VPIN Proxy (Volume-Synchronized Probability of Informed Trading)

Inspirações além da econofísica tradicional:
  - Tsallis (1988): entropia não-extensiva de sistemas estelares/turbulentos
  - Lyapunov: dinâmica de fluidos, estabilidade orbital (caos)
  - PSD β: espectro de Garrett-Munk (oceanografia), ruído estelar (astrofísica)
"""
import numpy as np
from dataclasses import dataclass
from typing import Optional, List, Dict, Any


@dataclass
class VolatilityRegime:
    vol_ratio: float       # vol_5 / vol_60
    vol_5: float
    vol_20: float
    vol_60: float
    regime: str            # "expanding" | "contracting" | "stable"


@dataclass
class MultiScaleHurst:
    hurst_short: float     # janela 30
    hurst_medium: float    # janela 100
    hurst_long: float      # janela 300
    regime_stability: float  # [0,1] — 1 = muito estável, 0 = divergente


@dataclass
class PhysicsResult:
    """Resultado consolidado de todas as features físicas."""
    # DFA
    dfa_alpha: float       # expoente DFA (≈ Hurst, mais robusto)
    # Lévy
    levy_tail: float       # expoente da cauda (α < 2 → Lévy-estável)
    # Volatilidade
    vol_ratio: float
    vol_regime: str        # "expanding" | "contracting" | "stable"
    # Multi-escala
    hurst_short: float
    hurst_medium: float
    hurst_long: float
    regime_stability: float
    # Novas features (astronomia/oceanografia)
    tsallis_entropy: float   # entropia não-extensiva [0, 1]
    lyapunov_exp: float      # expoente de Lyapunov normalizado [-1, 1]
    psd_beta: float          # slope PSD (0=branco, 1=rosa, 2=marrom)


class PhysicsFeatures:
    """
    Cálculo de features físicas avançadas para séries de preços.

    Todas as funções são estáticas e trabalham com arrays numpy.
    """

    @staticmethod
    def dfa(ts: np.ndarray, scales: Optional[list] = None) -> float:
        """
        Detrended Fluctuation Analysis (DFA).

        Estimador de Hurst mais robusto que R/S para séries não-estacionárias.

        Algoritmo:
          1. Integra a série: y[k] = sum(ts[:k] - mean(ts))
          2. Divide em janelas de tamanho s
          3. Fit linear em cada janela → remove tendência local
          4. Calcula RMS dos resíduos: F(s) = sqrt(mean(residual²))
          5. Fit log-log: F(s) ~ s^α → retorna α

        α ≈ H (Hurst), mais confiável em crypto (não-estacionário).
        α > 0.5 → persistente (trending)
        α < 0.5 → antipersistente (mean-reverting)

        Args:
            ts: Série temporal de preços ou retornos
            scales: Lista de escalas para DFA (default: geométricas de 10 a len/4)

        Returns:
            alpha: Expoente DFA [0.0, 1.0]
        """
        n = len(ts)
        if n < 40:
            return 0.5

        # Integração (perfil)
        mean_ts = np.mean(ts)
        y = np.cumsum(ts - mean_ts)

        # Escalas (geométricas)
        if scales is None:
            min_s = max(10, n // 20)
            max_s = n // 4
            if min_s >= max_s:
                return 0.5
            scales = np.unique(np.logspace(
                np.log10(min_s), np.log10(max_s), num=15, dtype=int
            )).tolist()

        fluctuations = []
        valid_scales = []

        for s in scales:
            if s < 4 or s >= n:
                continue
            n_segs = n // s
            if n_segs < 2:
                continue

            rms_list = []
            for seg in range(n_segs):
                segment = y[seg * s:(seg + 1) * s]
                x_seg = np.arange(len(segment), dtype=float)
                # Fit linear — remove tendência local
                coeffs = np.polyfit(x_seg, segment, 1)
                trend = np.polyval(coeffs, x_seg)
                residual = segment - trend
                rms_list.append(np.sqrt(np.mean(residual ** 2)))

            if rms_list:
                fluctuations.append(np.mean(rms_list))
                valid_scales.append(s)

        if len(valid_scales) < 3:
            return 0.5

        # Fit log-log → F(s) ~ s^α
        log_s = np.log(np.array(valid_scales, dtype=float))
        log_f = np.log(np.array(fluctuations) + 1e-10)

        try:
            coeffs = np.polyfit(log_s, log_f, 1)
            alpha = float(np.clip(coeffs[0], 0.0, 1.0))
        except Exception:
            alpha = 0.5

        return alpha

    @staticmethod
    def levy_tail_index(returns: np.ndarray, tail_pct: float = 0.1) -> float:
        """
        Expoente da cauda de Lévy usando estimador de Hill.

        Mercados crypto têm fat tails (não-Gaussianos).
        P(|r| > x) ~ x^(-α)

        α < 2 → Lévy-estável (caudas muito pesadas, extremos frequentes)
        2 ≤ α < 3 → cauda pesada moderada
        α ≥ 3 → quase Gaussiano

        Estimador de Hill:
          α = k / sum(log(X_i / X_k))
          onde X_1 >= X_2 >= ... >= X_n são os valores absolutos ordenados
          e k = top tail_pct * n observações

        Args:
            returns: Array de retornos (log-returns ou pct)
            tail_pct: Fração da cauda para estimar (default: 10%)

        Returns:
            tail_alpha: Expoente de cauda (menor = caudas mais pesadas)
        """
        if len(returns) < 20:
            return 3.0

        abs_returns = np.abs(returns)
        abs_returns = abs_returns[abs_returns > 0]

        if len(abs_returns) < 10:
            return 3.0

        sorted_returns = np.sort(abs_returns)[::-1]
        k = max(5, int(len(sorted_returns) * tail_pct))
        k = min(k, len(sorted_returns) - 2)  # H6 fix: k+1-th order stat as threshold

        if k < 2:
            return 3.0

        # Hill estimator: α = k / Σ log(X_i / X_{k+1}) for i=1..k
        X_threshold = sorted_returns[k]  # (k+1)-th order statistic
        if X_threshold <= 0:
            return 3.0

        top_k = sorted_returns[:k]  # top k observations (excluding threshold)
        log_ratios = np.log(top_k / X_threshold)

        # Hill estimator: alpha = k / sum(log(X_i / X_threshold))
        sum_log = np.sum(log_ratios)
        if len(log_ratios) == 0 or sum_log < 1e-10:
            return 3.0  # default (normal distribution has alpha -> inf)

        hill_alpha = len(log_ratios) / sum_log
        return float(np.clip(hill_alpha, 0.5, 10.0))

    # Annualization factors per timeframe (F2 fix)
    ANNUALIZATION_FACTORS = {
        "1d": 252,
        "4h": 252 * 6,       # 6 candles of 4h per day
        "1h": 252 * 24,      # 24 candles per day
        "15m": 252 * 96,     # 96 candles per day
        "5m": 252 * 288,     # 288 candles per day
    }

    @staticmethod
    def volatility_regime(prices: np.ndarray, timeframe: str = "1h") -> VolatilityRegime:
        """
        Detecta regime de volatilidade via volatilidade realizada multi-janela.

        Compara vol de curto prazo com vol de longo prazo.
        vol_ratio = vol_5 / vol_60

        > 1.5 → volatilidade em expansão
        < 0.7 → volatilidade em compressão
        else  → estável

        Args:
            prices: Array de preços de fechamento
            timeframe: Timeframe dos dados para annualização correta

        Returns:
            VolatilityRegime com vol_ratio, vols individuais e regime detectado
        """
        if len(prices) < 65:
            return VolatilityRegime(1.0, 0.0, 0.0, 0.0, "stable")

        returns = np.diff(np.log(prices + 1e-10))

        # F2 fix: correct annualization factor per timeframe
        ann_factor = PhysicsFeatures.ANNUALIZATION_FACTORS.get(timeframe, 252 * 24)

        vol_5 = float(np.std(returns[-5:]) * np.sqrt(ann_factor) if len(returns) >= 5 else 0.0)
        vol_20 = float(np.std(returns[-20:]) * np.sqrt(ann_factor) if len(returns) >= 20 else 0.0)
        vol_60 = float(np.std(returns[-60:]) * np.sqrt(ann_factor) if len(returns) >= 60 else 0.0)

        if vol_60 < 1e-10:
            vol_ratio = 1.0
        else:
            vol_ratio = vol_5 / vol_60

        if vol_ratio > 1.5:
            regime = "expanding"
        elif vol_ratio < 0.7:
            regime = "contracting"
        else:
            regime = "stable"

        return VolatilityRegime(
            vol_ratio=round(vol_ratio, 4),
            vol_5=round(vol_5, 4),
            vol_20=round(vol_20, 4),
            vol_60=round(vol_60, 4),
            regime=regime,
        )

    @staticmethod
    def yang_zhang_volatility(open_arr: np.ndarray, high_arr: np.ndarray,
                              low_arr: np.ndarray, close_arr: np.ndarray,
                              window: int = 20,
                              timeframe: str = "1h") -> float:
        """
        Yang-Zhang volatility estimator (2000).

        14x more efficient than close-to-close, superior to Garman-Klass.
        Uses overnight + intraday + Rogers-Satchell components.

        sigma_YZ^2 = sigma_oj^2 + k * sigma_cj^2 + (1-k) * sigma_rs^2
        where k = 0.34 / (1 + (n+1)/(n-1))

        MED-09 fix: `timeframe` now parametrizes the annualization factor via
        ANNUALIZATION_FACTORS. Previously hardcoded to 6048 (1h), which understated
        annualized vol ~4x on 15m data and ~16x on 5m data.
        """
        if len(close_arr) < window + 1:
            return 0.0

        n = window
        # Use last window+1 bars (need previous close for overnight)
        o = open_arr[-(n+1):]
        h = high_arr[-(n+1):]
        l = low_arr[-(n+1):]
        c = close_arr[-(n+1):]

        # Overnight returns: log(open_t / close_{t-1})
        log_oc = np.log(o[1:] / np.maximum(c[:-1], 1e-10))

        # Close-to-open returns for sigma_oj
        sigma_oj_sq = np.var(log_oc, ddof=1)

        # Close-to-close returns for sigma_cj
        log_cc = np.log(c[1:] / np.maximum(c[:-1], 1e-10))
        sigma_cj_sq = np.var(log_cc, ddof=1)

        # Rogers-Satchell intraday volatility
        log_ho = np.log(h[1:] / np.maximum(o[1:], 1e-10))
        log_hc = np.log(h[1:] / np.maximum(c[1:], 1e-10))
        log_lo = np.log(l[1:] / np.maximum(o[1:], 1e-10))
        log_lc = np.log(l[1:] / np.maximum(c[1:], 1e-10))
        sigma_rs_sq = float(np.mean(log_ho * log_hc + log_lo * log_lc))
        sigma_rs_sq = max(sigma_rs_sq, 0.0)  # Can't be negative

        # Yang-Zhang combination
        k = 0.34 / (1.0 + (n + 1) / max(n - 1, 1))
        sigma_yz_sq = sigma_oj_sq + k * sigma_cj_sq + (1 - k) * sigma_rs_sq

        # Annualize with timeframe-specific factor (fallback to 1h if unknown)
        ann_factor = PhysicsFeatures.ANNUALIZATION_FACTORS.get(timeframe, 252 * 24)
        return float(np.sqrt(max(sigma_yz_sq, 0.0) * ann_factor))

    @staticmethod
    def multi_scale_hurst(prices: np.ndarray) -> MultiScaleHurst:
        """
        Hurst calculado em 3 escalas: curta (30), média (100), longa (300).

        Convergência entre escalas → regime robusto (alta confiança).
        Divergência → regime instável (baixa confiança).

        regime_stability = 1 - std(H_short, H_medium, H_long) * 4
        (std de 0.25 → stability = 0.0)

        Args:
            prices: Array de preços

        Returns:
            MultiScaleHurst com hurst em cada escala e regime_stability
        """
        from backend.core.strategies.base import BaseStrategy

        n = len(prices)

        h_short = BaseStrategy.hurst_exponent(prices[-min(30, n):])
        h_medium = BaseStrategy.hurst_exponent(prices[-min(100, n):])
        h_long = BaseStrategy.hurst_exponent(prices[-min(300, n):])

        hursts = np.array([h_short, h_medium, h_long])
        std_h = float(np.std(hursts))
        stability = float(np.clip(1.0 - std_h * 4, 0.0, 1.0))

        return MultiScaleHurst(
            hurst_short=round(h_short, 4),
            hurst_medium=round(h_medium, 4),
            hurst_long=round(h_long, 4),
            regime_stability=round(stability, 4),
        )

    # ─── Novas features: inspiradas em astrofísica e oceanografia ─────────────

    @staticmethod
    def tsallis_entropy(returns: np.ndarray, q: float = 1.5) -> float:
        """
        Entropia de Tsallis — entropia não-extensiva para sistemas complexos.

        Generaliza a entropia de Shannon para distribuições fat-tailed como
        mercados de crypto. Originada na física estatística (Tsallis, 1988),
        amplamente usada em astrofísica (distribuições de velocidade estelar,
        plasma do vento solar) e oceanografia (turbulência marinha).

        S_q = (1/(q-1)) × (1 - Σ p_i^q)
          q → 1 : reduz à entropia de Shannon
          q > 1 : subestima eventos raros — sensível ao núcleo da distribuição
          q < 1 : supersensível a eventos raros (heavy tails)

        Retorna valor normalizado [0, 1]:
          0 = baixa complexidade (predictável)
          1 = alta complexidade/caos

        Args:
            returns: Array de retornos (log-returns ou pct)
            q: Parâmetro de não-extensividade (default 1.5 para mercados)

        Returns:
            tsallis_s: Entropia de Tsallis normalizada [0, 1]
        """
        n = len(returns)
        if n < 10:
            return 0.5

        n_bins = max(10, min(50, n // 5))
        hist, bin_edges = np.histogram(returns, bins=n_bins, density=True)
        widths = np.diff(bin_edges)
        probs = hist * widths
        probs = probs[probs > 1e-10]

        if len(probs) == 0:
            return 0.5

        probs = probs / probs.sum()

        if abs(q - 1.0) < 0.01:
            # Limite Shannon (q → 1): evita cancelamento catastrófico em (1-Σp^q)/(q-1)
            s = float(-np.sum(probs * np.log(probs + 1e-10)))
            s_max = np.log(len(probs)) if len(probs) > 1 else 1.0
        else:
            s = float((1.0 - np.sum(probs ** q)) / (q - 1.0))
            n_b = len(probs)
            s_max = (1.0 - n_b ** (1.0 - q)) / (q - 1.0) if n_b > 1 else 1.0

        if s_max < 1e-10:
            return 0.5

        return float(np.clip(s / s_max, 0.0, 1.0))

    @staticmethod
    def lyapunov_exponent(prices: np.ndarray, emb_dim: int = 3, lag: int = 1) -> float:
        """
        Expoente de Lyapunov via algoritmo de Rosenstein — medida de caos/previsibilidade.

        Originado na mecânica celeste (Lyapunov, 1892) e dinâmica de fluidos.
        Usado em oceanografia para caracterizar turbulência caótica e em
        astrofísica para estabilidade de sistemas orbitais e dinâmica caótica
        de asteroides (expoentes de Lyapunov do sistema solar).

        λ > 0 → caótico (sensível a condições iniciais, imprevisível)
        λ ≈ 0 → borda do caos
        λ < 0 → estável / periódico / previsível

        Retorna valor normalizado [-1, 1]:
          -1 = altamente estável/previsível
           0 = borda do caos
          +1 = altamente caótico

        Algoritmo: reconstrução de espaço de fase por delay embedding +
        divergência média de vizinhos mais próximos.

        Args:
            prices: Array de preços de fechamento (min 30 recomendado)
            emb_dim: Dimensão do embedding (3 para crypto)
            lag: Delay temporal do embedding

        Returns:
            lyap_norm: Expoente de Lyapunov normalizado [-1, 1]
        """
        n = len(prices)
        min_n = (emb_dim - 1) * lag + 15
        if n < min_n:
            return 0.0

        log_prices = np.log(prices + 1e-10)
        n_points = n - (emb_dim - 1) * lag
        if n_points < 10:
            return 0.0

        # Reconstrução do espaço de fase por delay embedding
        embedding = np.zeros((n_points, emb_dim))
        for j in range(emb_dim):
            embedding[:, j] = log_prices[j * lag: j * lag + n_points]

        # Limita para velocidade
        max_pts = min(150, n_points)
        emb = embedding[-max_pts:]
        n_pts = len(emb)

        # Distâncias pairwise — F4 fix: cdist is more memory-efficient than O(n²) broadcast
        from scipy.spatial.distance import cdist
        distances = cdist(emb, emb, metric='euclidean')
        np.fill_diagonal(distances, np.inf)

        # Exclui vizinhos temporais (±5 passos) para evitar correlação trivial
        n_pts = len(emb)
        for idx in range(n_pts):
            lo = max(0, idx - 5)
            hi = min(n_pts, idx + 6)
            distances[idx, lo:hi] = np.inf

        min_idx = np.argmin(distances, axis=1)
        min_dist = distances[np.arange(n_pts), min_idx]

        # Estima divergência ao longo do tempo (Rosenstein)
        # Otimizado: evita loops aninhados profundos
        n_future = min(8, n_pts // 5)
        log_divs = []

        for steps in range(1, n_future + 1):
            # Vetoriza o cálculo do deslocamento temporal
            i_idx = np.arange(n_pts - steps)
            j_idx = min_idx[i_idx]
            
            # Filtra apenas índices válidos dentro do array deslocado
            mask = (j_idx + steps) < n_pts
            i_valid = i_idx[mask]
            j_valid = j_idx[mask]
            
            if len(i_valid) > 0:
                # Distância dos vizinhos após 'steps' passos
                d_t = np.sqrt(np.sum((emb[i_valid + steps] - emb[j_valid + steps])**2, axis=1))
                # Evita log de zero
                valid_dist_mask = (min_dist[i_valid] > 1e-12) & (d_t > 1e-12)
                if np.any(valid_dist_mask):
                    divs = np.log(d_t[valid_dist_mask] / min_dist[i_valid][valid_dist_mask])
                    log_divs.append(float(np.mean(divs)))

        if len(log_divs) < 3:
            return 0.0

        x = np.arange(len(log_divs), dtype=float)
        try:
            coeffs = np.polyfit(x, log_divs, 1)
            lyap = float(coeffs[0])
        except Exception:
            lyap = 0.0

        # Normaliza: slope típico em [-0.5, 0.5] → normaliza para [-1, 1]
        return float(np.clip(lyap * 5.0, -1.0, 1.0))

    @staticmethod
    def psd_beta(returns: np.ndarray) -> float:
        """
        Expoente β do Power Spectral Density via FFT — ruído colorido.

        P(f) ~ f^(-β) caracteriza a "cor" do ruído da série.

        Origem: astrofísica (ruído de pulsares, variabilidade estelar, vento solar),
        oceanografia (espectros de ondas oceânicas — Garrett-Munk spectrum,
        turbulência de correntes marinhas).

        β = 0: Ruído branco   — sem correlação temporal, imprevisível
        β = 1: Ruído rosa/flicker — escala invariante, borda da complexidade
        β = 2: Ruído marrom/Browniano — random walk (integração de ruído branco)
        β > 2: Hiperdifusão — forte memória e persistência

        Para mercados de crypto:
          β ≈ 1-1.5 → mercado saudável com alguma correlação
          β < 0.5   → ruído quase branco, sem memória (eficiente)
          β > 2.5   → super-persistente ou tendência forte

        Args:
            returns: Array de retornos (log-returns)

        Returns:
            beta: Expoente PSD ∈ [0, 3]
        """
        n = len(returns)
        if n < 32:
            return 1.0  # Rosa por default

        # FFT e cálculo do PSD
        r = returns - np.mean(returns)
        fft_vals = np.fft.rfft(r)
        psd = np.abs(fft_vals) ** 2
        freqs = np.fft.rfftfreq(n)

        # Frequências positivas (exclui DC e Nyquist)
        # M2 fix: cutoff adaptativo para séries curtas (min 3 ciclos completos)
        min_freq = max(3.0 / n, 0.005)
        valid = (freqs > min_freq) & (freqs < 0.45)
        if np.sum(valid) < 5:
            return 1.0

        log_f = np.log(freqs[valid])
        log_psd = np.log(psd[valid] + 1e-10)

        try:
            coeffs = np.polyfit(log_f, log_psd, 1)
            beta = float(-coeffs[0])  # Negativo porque P(f) ~ f^(-β)
        except Exception:
            beta = 1.0

        return float(np.clip(beta, 0.0, 3.0))

    # ─── Novas features: Quant Research ──────────────────────────────────────

    @staticmethod
    def garman_klass_volatility(
        opens: np.ndarray,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray,
        window: int = 20,
    ) -> float:
        """
        Garman-Klass Volatility — estimador OHLC mais eficiente que close-to-close.

        GK = sqrt(1/n * sum(0.5*ln(H/L)^2 - (2*ln2-1)*ln(C/O)^2))

        Usa informacao de OHLC completo, nao apenas close.
        5-8x mais eficiente que volatilidade close-to-close (Garman & Klass, 1980).

        Args:
            opens, highs, lows, closes: Arrays OHLC
            window: Janela de calculo (default 20)

        Returns:
            gk_vol: Volatilidade Garman-Klass anualizada [0, +inf)
        """
        n = min(len(opens), len(highs), len(lows), len(closes))
        if n < 5:
            return 0.0

        w = min(window, n)
        o = opens[-w:]
        h = highs[-w:]
        l = lows[-w:]
        c = closes[-w:]

        # Evita log(0)
        o = np.maximum(o, 1e-10)
        h = np.maximum(h, 1e-10)
        l = np.maximum(l, 1e-10)
        c = np.maximum(c, 1e-10)

        log_hl = np.log(h / l)
        log_co = np.log(c / o)

        gk = np.mean(0.5 * log_hl ** 2 - (2.0 * np.log(2.0) - 1.0) * log_co ** 2)
        gk_vol = float(np.sqrt(max(gk, 0.0)) * np.sqrt(252))

        return gk_vol

    @staticmethod
    def return_autocorrelation(returns: np.ndarray, lag: int = 1) -> float:
        """
        Autocorrelacao dos retornos — detecta momentum vs mean-reversion.

        Positiva → momentum (trend continuation)
        Negativa → mean-reversion (reversao)
        Zero → random walk (sem memoria)

        Usa correlacao de Pearson entre r[t] e r[t-lag].

        Args:
            returns: Array de retornos
            lag: Defasagem (default 1)

        Returns:
            autocorr: Autocorrelacao [-1, 1]
        """
        n = len(returns)
        if n < lag + 10:
            return 0.0

        r1 = returns[lag:]
        r0 = returns[:-lag]

        std1 = np.std(r1)
        std0 = np.std(r0)
        if std1 < 1e-10 or std0 < 1e-10:
            return 0.0

        corr = np.corrcoef(r0, r1)[0, 1]
        if np.isnan(corr):
            return 0.0

        return float(np.clip(corr, -1.0, 1.0))

    @staticmethod
    def realized_skewness(returns: np.ndarray, window: int = 60) -> float:
        """
        Realized Skewness — risco de crash.

        Skew negativo → cauda esquerda gorda → risco de quedas abruptas
        Skew positivo → cauda direita gorda → potencial de altas abruptas
        Zero → distribuicao simetrica

        Formula: skew = (1/n) * sum((r - mean)^3) / std^3

        Args:
            returns: Array de retornos
            window: Janela de calculo (default 60)

        Returns:
            skew: Skewness [-3, 3] (clipped)
        """
        n = len(returns)
        if n < 10:
            return 0.0

        w = min(window, n)
        r = returns[-w:]

        mean_r = np.mean(r)
        std_r = np.std(r)
        if std_r < 1e-10:
            return 0.0

        skew = float(np.mean(((r - mean_r) / std_r) ** 3))
        return float(np.clip(skew, -3.0, 3.0))

    @staticmethod
    def amihud_illiquidity(returns: np.ndarray, volumes: np.ndarray, window: int = 20) -> float:
        """
        Amihud Illiquidity Ratio — impacto de preco por volume.

        ILLIQ = (1/n) * sum(|r_t| / volume_t)

        Alta iliquidez → mercado fino, mais slippage
        Baixa iliquidez → mercado liquido, execucao eficiente

        Referencia: Amihud (2002), "Illiquidity and stock returns".

        Args:
            returns: Array de retornos absolutos
            volumes: Array de volumes correspondentes
            window: Janela de calculo (default 20)

        Returns:
            illiq: Iliquidez normalizada [0, 1]
        """
        n = min(len(returns), len(volumes))
        if n < 5:
            return 0.0

        w = min(window, n)
        r = np.abs(returns[-w:])
        v = volumes[-w:]

        # Evita divisao por zero
        valid = v > 1e-10
        if valid.sum() < 3:
            return 0.0

        illiq_raw = float(np.mean(r[valid] / v[valid]))

        # Normaliza para [0, 1] usando tanh (valores tipicos sao muito pequenos)
        illiq_norm = float(np.tanh(illiq_raw * 1e6))  # Escala para crypto (volumes altos)
        return float(np.clip(illiq_norm, 0.0, 1.0))

    # ─── Microestrutura — OHLCV Proxies ──────────────────────────────────────
    # Estimam sinais de microestrutura a partir de dados de candle quando
    # orderbook/trade tape reais não estão disponíveis (evolução/backtest).

    @staticmethod
    def obi_proxy(opens: np.ndarray, highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, window: int = 5) -> float:
        """
        Order Book Imbalance estimado pela posição do corpo do candle no range.

        Se close está perto de high → pressão de compra (bids dominam).
        Se close está perto de low → pressão de venda (asks dominam).

        obi_bar = (close - open) / (high - low)
        Retorna média rolante das últimas `window` barras.

        Returns:
            obi: [-1, 1]
        """
        n = len(closes)
        if n < 2:
            return 0.0

        w = min(window, n)
        o = opens[-w:]
        h = highs[-w:]
        l = lows[-w:]
        c = closes[-w:]

        ranges = h - l
        valid = ranges > 1e-10
        if valid.sum() == 0:
            return 0.0

        obi_bars = np.where(valid, (c - o) / ranges, 0.0)
        return float(np.clip(np.mean(obi_bars), -1.0, 1.0))

    @staticmethod
    def tfi_proxy(opens: np.ndarray, highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, volumes: np.ndarray, window: int = 10) -> float:
        """
        Trade Flow Imbalance estimado por volume direcional.

        Cada barra: se close > open → volume é "buy", senão "sell".
        TFI = (buy_vol - sell_vol) / total_vol nas últimas `window` barras.

        Returns:
            tfi: [-1, 1]
        """
        n = min(len(closes), len(volumes))
        if n < 2:
            return 0.0

        w = min(window, n)
        o = opens[-w:]
        c = closes[-w:]
        v = volumes[-w:]

        buy_mask = c >= o
        buy_vol = float(np.sum(v[buy_mask]))
        sell_vol = float(np.sum(v[~buy_mask]))
        total = buy_vol + sell_vol

        if total < 1e-10:
            return 0.0

        return float(np.clip((buy_vol - sell_vol) / total, -1.0, 1.0))

    @staticmethod
    def vpin_proxy_ohlcv(opens: np.ndarray, highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, volumes: np.ndarray, window: int = 20) -> float:
        """
        VPIN estimado via decomposição de volume por posição do close no range.

        buy_pct = (close - low) / (high - low)  (Bulk Volume Classification)
        buy_vol = volume * buy_pct
        sell_vol = volume * (1 - buy_pct)
        vpin = mean(|buy_vol - sell_vol| / volume)

        Referência: Easley, Lopez de Prado, O'Hara (2012).

        Returns:
            vpin: [0, 1]
        """
        n = min(len(closes), len(volumes))
        if n < 2:
            return 0.0

        w = min(window, n)
        h = highs[-w:]
        l = lows[-w:]
        c = closes[-w:]
        v = volumes[-w:]

        ranges = h - l
        valid = (ranges > 1e-10) & (v > 1e-10)
        if valid.sum() == 0:
            return 0.0

        buy_pct = np.where(valid, np.clip((c - l) / ranges, 0.0, 1.0), 0.5)
        buy_vol = v * buy_pct
        sell_vol = v * (1.0 - buy_pct)

        imbalance = np.abs(buy_vol - sell_vol)
        vpin_vals = np.where(v > 1e-10, imbalance / v, 0.0)

        return float(np.clip(np.mean(vpin_vals[valid]), 0.0, 1.0))

    @staticmethod
    def oi_change_from_series(oi_array: Optional[np.ndarray], index: int) -> float:
        """
        Variação percentual de Open Interest entre bar atual e anterior.

        Se oi_array não disponível, retorna 0.0 (graceful degradation).

        Returns:
            oi_change: float (tipicamente -0.1 a 0.1)
        """
        if oi_array is None or index < 1 or index >= len(oi_array):
            return 0.0

        prev = oi_array[index - 1]
        curr = oi_array[index]

        if prev < 1e-10:
            return 0.0

        return float(np.clip((curr - prev) / prev, -1.0, 1.0))

    # ─── Microestrutura (Tier 0) — Real orderbook/trade data ──────────────────

    @staticmethod
    def order_book_imbalance(bids: List[List[float]], asks: List[List[float]], depth: int = 10) -> float:
        """
        Order Book Imbalance (OBI).
        
        Mede a pressão de compra vs venda no book.
        OBI = (BidVol - AskVol) / (BidVol + AskVol)
        
        Args:
            bids: Lista de [preço, tamanho] do lado da compra
            asks: Lista de [preço, tamanho] do lado da venda
            depth: Profundidade a considerar (ex: top 10 níveis)
            
        Returns:
            obi: [-1, 1] (Negativo = pressão de venda, Positivo = pressão de compra)
        """
        if not bids or not asks:
            return 0.0
            
        bid_vol = sum(float(b[1]) for b in bids[:depth])
        ask_vol = sum(float(a[1]) for a in asks[:depth])
        
        total_vol = bid_vol + ask_vol
        if total_vol < 1e-10:
            return 0.0
            
        return float((bid_vol - ask_vol) / total_vol)

    @staticmethod
    def trade_flow_imbalance(trades: List[Dict[str, Any]]) -> float:
        """
        Trade Flow Imbalance (TFI).
        
        Baseado em trades recentes (agressão).
        TFI = (BuyVol - SellVol) / TotalVol
        
        Args:
            trades: Lista de dicts com chave 'side' ('Buy'/'Sell') e 'size'
            
        Returns:
            tfi: [-1, 1]
        """
        if not trades:
            return 0.0
            
        buy_vol = sum(float(t['size']) for t in trades if t['side'] == 'Buy')
        sell_vol = sum(float(t['size']) for t in trades if t['side'] == 'Sell')
        
        total = buy_vol + sell_vol
        if total < 1e-10:
            return 0.0
            
        return float((buy_vol - sell_vol) / total)

    @staticmethod
    def vpin_proxy(trades: List[Dict[str, Any]], bucket_vol: float = 1000.0) -> float:
        """
        VPIN Proxy (Volume-Synchronized Probability of Informed Trading).
        
        Mede o desequilíbrio de fluxo em 'buckets' de volume.
        Simplificado: |BuyVol - SellVol| / TotalVol (sem bucketing complexo por enquanto).
        
        Alta VPIN sugere toxicidade no fluxo (traders informados agindo).
        
        Returns:
            vpin: [0, 1]
        """
        tfi = PhysicsFeatures.trade_flow_imbalance(trades)
        return abs(tfi)

    @classmethod
    def compute_all(cls, prices: np.ndarray) -> PhysicsResult:
        """
        Computa todas as features físicas de uma vez.

        Args:
            prices: Array de preços de fechamento (min 100 recomendado)

        Returns:
            PhysicsResult com todas as features
        """
        returns = np.diff(np.log(prices + 1e-10)) if len(prices) > 1 else np.array([0.0])

        dfa_alpha = cls.dfa(returns)
        levy_tail = cls.levy_tail_index(returns)
        vol_reg = cls.volatility_regime(prices)
        ms_hurst = cls.multi_scale_hurst(prices)
        tsallis = cls.tsallis_entropy(returns)
        lyap = cls.lyapunov_exponent(prices)
        psd_b = cls.psd_beta(returns)

        return PhysicsResult(
            dfa_alpha=dfa_alpha,
            levy_tail=levy_tail,
            vol_ratio=vol_reg.vol_ratio,
            vol_regime=vol_reg.regime,
            hurst_short=ms_hurst.hurst_short,
            hurst_medium=ms_hurst.hurst_medium,
            hurst_long=ms_hurst.hurst_long,
            regime_stability=ms_hurst.regime_stability,
            tsallis_entropy=tsallis,
            lyapunov_exp=lyap,
            psd_beta=psd_b,
        )
