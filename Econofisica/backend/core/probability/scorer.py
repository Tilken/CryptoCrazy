"""
Motor de scoring probabilístico para trades.

Combina features físicas em P(win) usando regressão logística estilo Bayesiano.

P(win) = sigmoid(w0 + Σ wi × fi(x))

Features normalizadas [-1, +1]:
  f_hurst    = (H - 0.5) * 2          → positivo = trending, negativo = mean-rev
  f_entropy  = -(entropy - 0.5) * 2   → negativo = caótico (penaliza)
  f_kalman   = desvio_kalman norm      → desvio do preço justo (ajustado por direção)
  f_dfa      = (dfa_alpha - 0.5) * 2
  f_vol      = -(vol_ratio - 1.0)     → alta vol penaliza
  f_stability = regime_stability * 2 - 1
  f_tsallis  = -(tsallis - 0.5) * 2  → alta complexidade penaliza
  f_lyapunov = -lyapunov_norm         → alto caos penaliza (já normalizado)
  f_psd      = clip((beta-1)/1, -1,1) → pink noise favorece
"""
import numpy as np
from dataclasses import dataclass
from typing import Optional
import logging

logger = logging.getLogger(__name__)


def _sigmoid(x: float) -> float:
    """Função sigmoide numericamente estável."""
    x = float(np.clip(x, -20, 20))
    return 1.0 / (1.0 + np.exp(-x))


@dataclass
class ScorerWeights:
    """Pesos do modelo probabilístico."""
    w0: float = 0.0           # Bias (prior neutro)
    w_hurst: float = 0.8      # Hurst favorece regime persistente
    w_entropy: float = -0.6   # Alta entropia penaliza
    w_kalman: float = 0.5     # Desvio de Kalman favorece entradas
    w_dfa: float = 0.7        # DFA complementa Hurst (mais robusto)
    w_vol: float = -0.4       # Alta vol penaliza
    w_stability: float = 0.6  # Estabilidade de regime favorece
    # Novas features: astronomia / oceanografia
    w_tsallis: float = 0.4    # Entropia de Tsallis (alta = caótico → penaliza)
    w_lyapunov: float = -0.5  # Lyapunov (alto = caótico → penaliza)
    w_psd: float = 0.3        # PSD beta (pink noise ≈ 1 → favorece)
    # Quant Research
    w_autocorr: float = 0.0   # Autocorrelacao (evolvido pelo DE)
    # Tier 0: Microestrutura
    w_obi: float = 0.6        # Order Book Imbalance (favorece lado com mais volume)
    w_tfi: float = 0.5        # Trade Flow Imbalance (favorece lado agressor)
    w_vpin: float = -0.4      # VPIN (alta toxicidade penaliza P_win)
    w_oi: float = 0.3         # Open Interest (confirmação de tendência)
    # Tier 7: Ising (Econofísica 2.0)
    # Convention (2026-05-14 fix): f_ising is HIGH when market is healthy (low
    # herding) and NEGATIVE under strong herding. So w_ising_chi POSITIVE means
    # "trust the signal more when the market isn't bandwagoning."
    w_ising_chi: float = 0.5  # Higher = stronger penalty when ising_chi is high
    # HIGH-10 fix (2026-04-16): Levy penalty weight was hardcoded 1.0 in `score()`,
    # dominating the logit whenever alpha < 2 (very common in crypto). Now it's
    # a configurable attribute, defaulting to 1.0 to preserve prior behavior.
    # Can be reduced (e.g. 0.3) to stop the penalty from overwhelming other features,
    # or promoted to a genome parameter in a future dimensionality bump.
    w_levy: float = 1.0       # Lévy-tail risk penalty weight


class TradeScorer:
    """
    Combina features físicas em P(win) usando pesos aprendidos.

    Priors físicos iniciais:
    - Trending + DFA alto → favorece seguir tendência
    - Alta entropia / Tsallis → reduz P(win)
    - Lévy tail baixo (caudas pesadas) → penalidade de risco
    - Alta volatilidade → penaliza entrada
    - Lyapunov positivo (caos) → penaliza
    - PSD beta ≈ 1 (pink noise) → mercado com estrutura útil
    - OBI/TFI positivo → favorece compra
    - VPIN alto → toxicidade, penaliza
    """

    def __init__(self, weights: Optional[ScorerWeights] = None):
        self.weights = weights or ScorerWeights()

    def _extract_features(self, features: dict, action: str) -> dict:
        """Normaliza features para [-1, +1] e ajusta por direção da ação."""
        hurst = float(features.get("hurst", 0.5))
        entropy = float(features.get("entropy", 0.5))
        dfa_alpha = float(features.get("dfa_alpha", 0.5))
        vol_ratio = float(features.get("vol_ratio", 1.0))
        regime_stability = float(features.get("regime_stability", 0.5))

        # Kalman: preço abaixo do justo → favorece compra, acima → favorece venda
        kalman_deviation = float(features.get("kalman_deviation", 0.0))
        if action == "buy":
            f_kalman = float(np.clip(-kalman_deviation, -1.0, 1.0))
        elif action == "sell":
            f_kalman = float(np.clip(kalman_deviation, -1.0, 1.0))
        else:
            f_kalman = 0.0

        f_hurst = float(np.clip((hurst - 0.5) * 2, -1.0, 1.0))
        f_entropy = float(np.clip(-(entropy - 0.5) * 2, -1.0, 1.0))
        f_dfa = float(np.clip((dfa_alpha - 0.5) * 2, -1.0, 1.0))
        f_vol = float(np.clip(-(vol_ratio - 1.0), -1.0, 1.0))
        f_stability = float(np.clip(regime_stability * 2 - 1, -1.0, 1.0))

        # Penalidade por Lévy tail pesado (α < 2 → caudas extremas frequentes).
        # Default 2.0 = neutro (stable Cauchy boundary). Antes era 3.0 (sem
        # penalty) — mas com clip[-1, 0] o default produzia (2-3)/2=-0.5 →
        # penalty espúria de -w_levy*0.5 sempre que feature não calculada.
        levy_tail = float(features.get("levy_tail", 2.0))
        levy_penalty = float(np.clip((2.0 - levy_tail) / 2.0, -1.0, 0.0))

        # ── Novas features (astronomia / oceanografia) ──────────────────────
        # Tsallis: alta entropia = alta complexidade = penaliza
        tsallis = float(features.get("tsallis_entropy", 0.5))
        f_tsallis = float(np.clip(-(tsallis - 0.5) * 2, -1.0, 1.0))

        # Lyapunov: já normalizado [-1, 1]; positivo = caótico = ruim
        lyapunov = float(features.get("lyapunov_exponent", 0.0))
        f_lyapunov = float(np.clip(-lyapunov, -1.0, 1.0))

        # PSD beta: beta=1 (rosa) é ótimo → f_psd=0; beta<1 (branco) → negativo;
        # beta=2 (marrom) → positivo (persistência moderada favorece)
        psd_beta = float(features.get("psd_beta", 1.0))
        f_psd = float(np.clip((psd_beta - 1.0) / 1.5, -1.0, 1.0))

        # Autocorrelação: positiva = momentum (buy favorecido se trending),
        # negativa = mean-reversion (buy favorecido se reversing)
        autocorr = float(features.get("autocorrelation", 0.0))
        if action == "buy":
            f_autocorr = float(np.clip(autocorr * 2.0, -1.0, 1.0))
        elif action == "sell":
            f_autocorr = float(np.clip(-autocorr * 2.0, -1.0, 1.0))
        else:
            f_autocorr = 0.0

        # ── Microestrutura (Tier 0) ──────────────────────────────────────────
        # OBI/TFI: positivo favorece compra
        obi = float(features.get("obi", 0.0))
        tfi = float(features.get("tfi", 0.0))
        vpin = float(features.get("vpin", 0.0))
        oi_change = float(features.get("oi_change", 0.0)) # % de mudança do OI

        if action == "buy":
            f_obi = float(np.clip(obi, -1.0, 1.0))
            f_tfi = float(np.clip(tfi, -1.0, 1.0))
            f_oi = float(np.clip(oi_change * 5.0, -1.0, 1.0)) # Sensível a mudanças de 20%
        elif action == "sell":
            f_obi = float(np.clip(-obi, -1.0, 1.0))
            f_tfi = float(np.clip(-tfi, -1.0, 1.0))
            f_oi = float(np.clip(oi_change * 5.0, -1.0, 1.0)) # OI subindo confirma tendência em ambos lados
        else:
            f_obi = f_tfi = f_oi = 0.0

        f_vpin = float(np.clip(-vpin, -1.0, 0.0)) # Apenas penaliza

        # ── Ising Model (Tier 7) ────────────────────────────────────────────
        # f_ising: high when market is healthy (low herding), negative when
        # there is strong herding (ising_chi close to 1).
        #
        # Default 0.5 = neutral when feature is missing or use_ising disabled.
        # Earlier default 0.0 gave a bogus full bonus (f_ising=+1) every time
        # the feature wasn't computed — observed in 2026-05-15 forensic on
        # bots that had use_ising < 0.5: contribution +1.9 favoring trades
        # that had no business being opened.
        ising_chi = float(features.get("ising_susceptibility", 0.5))
        f_ising = float(np.clip(1.0 - 2.0 * ising_chi, -1.0, 1.0))

        return {
            "f_hurst": f_hurst,
            "f_entropy": f_entropy,
            "f_kalman": f_kalman,
            "f_dfa": f_dfa,
            "f_vol": f_vol,
            "f_stability": f_stability,
            "levy_penalty": levy_penalty,
            "f_tsallis": f_tsallis,
            "f_lyapunov": f_lyapunov,
            "f_psd": f_psd,
            "f_autocorr": f_autocorr,
            "f_obi": f_obi,
            "f_tfi": f_tfi,
            "f_vpin": f_vpin,
            "f_oi": f_oi,
            "f_ising": f_ising,
        }

    def score(self, features: dict, action: str) -> tuple:
        """
        Calcula P(win) para a ação proposta dado o contexto de mercado.

        Args:
            features: Dict com hurst, entropy, dfa_alpha, vol_ratio,
                      regime_stability, levy_tail, kalman_deviation,
                      tsallis_entropy, lyapunov_exponent, psd_beta,
                      obi, tfi, vpin, oi_change
            action: "buy" | "sell" | "hold"

        Returns:
            (p_win, contributions): probabilidade e contribuição de cada feature
        """
        if action == "hold":
            return 0.5, {}

        w = self.weights
        f = self._extract_features(features, action)

        # HIGH-10: levy_penalty now uses configurable w.w_levy instead of hardcoded 1.0
        logit = (
            w.w0
            + w.w_hurst * f["f_hurst"]
            + w.w_entropy * f["f_entropy"]
            + w.w_kalman * f["f_kalman"]
            + w.w_dfa * f["f_dfa"]
            + w.w_vol * f["f_vol"]
            + w.w_stability * f["f_stability"]
            + w.w_levy * f["levy_penalty"]
            + w.w_tsallis * f["f_tsallis"]
            + w.w_lyapunov * f["f_lyapunov"]
            + w.w_psd * f["f_psd"]
            + w.w_autocorr * f["f_autocorr"]
            + w.w_obi * f["f_obi"]
            + w.w_tfi * f["f_tfi"]
            + w.w_vpin * f["f_vpin"]
            + w.w_oi * f["f_oi"]
            + w.w_ising_chi * f["f_ising"]
        )

        if not np.isfinite(logit):
            logit = 0.0
        p_win = _sigmoid(logit)

        contributions = {
            "hurst": round(w.w_hurst * f["f_hurst"], 4),
            "entropy": round(w.w_entropy * f["f_entropy"], 4),
            "kalman": round(w.w_kalman * f["f_kalman"], 4),
            "dfa": round(w.w_dfa * f["f_dfa"], 4),
            "vol_regime": round(w.w_vol * f["f_vol"], 4),
            "regime_stability": round(w.w_stability * f["f_stability"], 4),
            "levy_risk": round(f["levy_penalty"], 4),
            "tsallis": round(w.w_tsallis * f["f_tsallis"], 4),
            "lyapunov": round(w.w_lyapunov * f["f_lyapunov"], 4),
            "psd_beta": round(w.w_psd * f["f_psd"], 4),
            "autocorr": round(w.w_autocorr * f["f_autocorr"], 4),
            "obi": round(w.w_obi * f["f_obi"], 4),
            "tfi": round(w.w_tfi * f["f_tfi"], 4),
            "vpin": round(w.w_vpin * f["f_vpin"], 4),
            "oi": round(w.w_oi * f["f_oi"], 4),
            "ising": round(w.w_ising_chi * f["f_ising"], 4),
        }

        return round(float(p_win), 4), contributions

    def update_weights(self, trade_outcomes: list, learning_rate: float = 0.01):
        """
        Atualiza pesos via gradient descent com base em trades históricos.

        HIGH-11 fix (2026-04-16):
          Previously we used `p_win_predicted` (recorded at trade-open time) as
          the prediction inside the gradient. But `p_win_predicted` reflects
          weights as they were when that trade was entered — not the current
          weights being updated. After the first few updates, the gradient
          `(y - p_old)` was computed against the wrong model, creating a
          systematic bias that degraded convergence.

          Correct SGD: recompute `p` with the CURRENT weights for each sample
          (this is stochastic gradient descent in the proper sense).

        Args:
            trade_outcomes: Lista de {features, action, outcome (0 ou 1), p_win_predicted}
            learning_rate: Taxa de aprendizado
        """
        if not trade_outcomes:
            return

        w = self.weights

        for outcome_data in trade_outcomes:
            features = outcome_data.get("features", {})
            action = outcome_data.get("action", "hold")
            y = float(outcome_data.get("outcome", 0))

            if action == "hold":
                continue

            f = self._extract_features(features, action)

            # HIGH-11: recompute p using CURRENT weights (not the stale one
            # stored at trade-open time). Matches the logit formula in score().
            logit = (
                w.w0
                + w.w_hurst * f["f_hurst"]
                + w.w_entropy * f["f_entropy"]
                + w.w_kalman * f["f_kalman"]
                + w.w_dfa * f["f_dfa"]
                + w.w_vol * f["f_vol"]
                + w.w_stability * f["f_stability"]
                + w.w_levy * f["levy_penalty"]
                + w.w_tsallis * f["f_tsallis"]
                + w.w_lyapunov * f["f_lyapunov"]
                + w.w_psd * f["f_psd"]
                + w.w_autocorr * f["f_autocorr"]
                + w.w_obi * f["f_obi"]
                + w.w_tfi * f["f_tfi"]
                + w.w_vpin * f["f_vpin"]
                + w.w_oi * f["f_oi"]
                + w.w_ising_chi * f["f_ising"]
            )
            if not np.isfinite(logit):
                logit = 0.0
            p = _sigmoid(logit)
            error = y - p  # Gradiente do log-likelihood binário (com p atualizado)

            w.w0 += learning_rate * error
            w.w_hurst += learning_rate * error * f["f_hurst"]
            w.w_entropy += learning_rate * error * f["f_entropy"]
            w.w_kalman += learning_rate * error * f["f_kalman"]
            w.w_dfa += learning_rate * error * f["f_dfa"]
            w.w_vol += learning_rate * error * f["f_vol"]
            w.w_stability += learning_rate * error * f["f_stability"]
            w.w_levy += learning_rate * error * f["levy_penalty"]
            w.w_tsallis += learning_rate * error * f["f_tsallis"]
            w.w_lyapunov += learning_rate * error * f["f_lyapunov"]
            w.w_psd += learning_rate * error * f["f_psd"]
            w.w_autocorr += learning_rate * error * f["f_autocorr"]
            w.w_obi += learning_rate * error * f["f_obi"]
            w.w_tfi += learning_rate * error * f["f_tfi"]
            w.w_vpin += learning_rate * error * f["f_vpin"]
            w.w_oi += learning_rate * error * f["f_oi"]
            w.w_ising_chi += learning_rate * error * f["f_ising"]

        logger.info(f"Pesos atualizados com {len(trade_outcomes)} trades")

    def get_weights_dict(self) -> dict:
        """Serializa pesos para JSON."""
        w = self.weights
        return {
            "w0": w.w0, "w_hurst": w.w_hurst, "w_entropy": w.w_entropy,
            "w_kalman": w.w_kalman, "w_dfa": w.w_dfa, "w_vol": w.w_vol,
            "w_stability": w.w_stability, "w_tsallis": w.w_tsallis,
            "w_lyapunov": w.w_lyapunov, "w_psd": w.w_psd,
            "w_autocorr": w.w_autocorr,
            "w_obi": w.w_obi, "w_tfi": w.w_tfi, "w_vpin": w.w_vpin, "w_oi": w.w_oi,
            "w_ising_chi": w.w_ising_chi,
            "w_levy": w.w_levy,  # HIGH-10
        }

    def load_weights_dict(self, d: dict):
        """Carrega pesos de um dict."""
        w = self.weights
        w.w0 = float(d.get("w0", w.w0))
        w.w_hurst = float(d.get("w_hurst", w.w_hurst))
        w.w_entropy = float(d.get("w_entropy", w.w_entropy))
        w.w_kalman = float(d.get("w_kalman", w.w_kalman))
        w.w_dfa = float(d.get("w_dfa", w.w_dfa))
        w.w_vol = float(d.get("w_vol", w.w_vol))
        w.w_stability = float(d.get("w_stability", w.w_stability))
        w.w_tsallis = float(d.get("w_tsallis", w.w_tsallis))
        w.w_lyapunov = float(d.get("w_lyapunov", w.w_lyapunov))
        w.w_psd = float(d.get("w_psd", w.w_psd))
        w.w_autocorr = float(d.get("w_autocorr", w.w_autocorr))
        w.w_obi = float(d.get("w_obi", w.w_obi))
        w.w_tfi = float(d.get("w_tfi", w.w_tfi))
        w.w_vpin = float(d.get("w_vpin", w.w_vpin))
        w.w_oi = float(d.get("w_oi", w.w_oi))
        w.w_ising_chi = float(d.get("w_ising_chi", w.w_ising_chi))
        w.w_levy = float(d.get("w_levy", w.w_levy))  # HIGH-10
