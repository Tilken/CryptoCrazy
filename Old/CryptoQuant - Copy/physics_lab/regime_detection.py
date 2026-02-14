"""
Detecção automática de mudanças de regime usando HMM.

Detecta:
1. Bull market (alta volatilidade, retornos positivos)
2. Bear market (alta volatilidade, retornos negativos)
3. Sideways (baixa volatilidade, retornos neutros)
"""

import numpy as np
from typing import Tuple, Dict, Optional

try:
    from hmmlearn import hmm
    _HAS_HMM = True
except ImportError:
    _HAS_HMM = False


def infer_strategy_type(individual) -> str:
    """
    Inferência simples do tipo de estratégia a partir da árvore GP.
    Fallback: 'trend_following'.
    """
    try:
        from deap import gp
        expr = individual
        names = [n.name for n in expr if isinstance(n, gp.Primitive)]
        # Heurística: se tem muitos "mean_revert" ou "revert" -> mean_reversion
        if any("revert" in n.lower() or "mean" in n.lower() for n in names):
            return "mean_reversion"
        if any("break" in n.lower() or "breakout" in n.lower() for n in names):
            return "breakout"
        if any("contrar" in n.lower() for n in names):
            return "contrarian"
    except Exception:
        pass
    return "trend_following"


class RegimeDetector:
    """
    Usa Hidden Markov Model para detectar regimes de mercado.
    """

    def __init__(self, n_regimes: int = 3):
        """
        Args:
            n_regimes: Número de regimes (padrão 3: bull/bear/sideways)
        """
        self.n_regimes = n_regimes
        self.model = None
        self.regime_stats: Optional[Dict] = None
        self.regime_labels: Optional[Dict[int, str]] = None

    def fit(self, returns: np.ndarray, n_iter: int = 100) -> None:
        """
        Treina HMM nos retornos históricos.

        Args:
            returns: Array de retornos
            n_iter: Iterações de EM
        """
        if not _HAS_HMM:
            raise ImportError("hmmlearn nao instalado. pip install hmmlearn")

        returns = np.asarray(returns, dtype=float).reshape(-1, 1)
        X = np.column_stack([returns.ravel(), np.abs(returns.ravel())])

        self.model = hmm.GaussianHMM(
            n_components=self.n_regimes,
            covariance_type="full",
            n_iter=n_iter,
            random_state=42,
        )
        self.model.fit(X)

        states = self.model.predict(X)
        self._label_regimes(returns.ravel(), states)

    def _label_regimes(self, returns: np.ndarray, states: np.ndarray) -> None:
        """Identifica qual estado = bull/bear/sideways."""
        self.regime_stats = {}
        for state in range(self.n_regimes):
            mask = states == state
            state_returns = returns[mask]
            self.regime_stats[state] = {
                "mean_return": float(np.mean(state_returns)),
                "volatility": float(np.std(state_returns)) if len(state_returns) > 0 else 0.0,
                "count": int(np.sum(mask)),
            }

        sorted_states = sorted(
            self.regime_stats.items(),
            key=lambda x: x[1]["mean_return"],
        )
        self.regime_labels = {
            sorted_states[0][0]: "bear",
            sorted_states[1][0]: "sideways",
            sorted_states[2][0]: "bull",
        }
        if self.n_regimes != 3:
            labels_list = ["bear", "sideways", "bull"]
            for i, (s, _) in enumerate(sorted_states):
                if s not in self.regime_labels:
                    self.regime_labels[s] = labels_list[min(i, 2)]

    def predict_current_regime(
        self,
        recent_returns: np.ndarray,
        lookback: int = 20,
    ) -> Tuple[str, float]:
        """
        Prevê regime atual baseado em retornos recentes.

        Returns:
            (regime_name, confidence)
        """
        if self.model is None:
            raise ValueError("Model not fitted! Call .fit() first")

        recent = np.asarray(recent_returns, dtype=float)
        if len(recent) < lookback:
            lookback = len(recent)
        if lookback <= 0:
            return "sideways", 0.5

        X = np.column_stack([
            recent[-lookback:],
            np.abs(recent[-lookback:]),
        ])
        try:
            states = self.model.predict(X)
            current_state = int(states[-1])
            # Confiança = proporção da janela no mesmo regime
            confidence = float(np.mean(states == current_state))
            regime_name = self.regime_labels.get(current_state, "sideways")
            return regime_name, confidence
        except Exception:
            return "sideways", 0.5

    def get_regime_transitions(self) -> np.ndarray:
        """Retorna matriz de transição entre regimes."""
        if self.model is None:
            raise ValueError("Model not fitted!")
        return np.asarray(self.model.transmat_)


class RegimeFilter:
    """
    Filtra sinais de trading baseado em regime atual.
    """

    @staticmethod
    def should_trade(
        strategy_type: str,
        current_regime: str,
        confidence: float,
        min_confidence: float = 0.7,
    ) -> bool:
        """
        Decide se deve executar trade baseado em regime.

        Args:
            strategy_type: 'trend_following', 'mean_reversion', etc.
            current_regime: 'bull', 'bear', 'sideways'
            confidence: Confiança na detecção (0-1)
            min_confidence: Mínimo para tradear

        Returns:
            True se deve tradear
        """
        if confidence < min_confidence:
            return False

        compatibility = {
            "trend_following": ["bull", "bear"],
            "mean_reversion": ["sideways"],
            "breakout": ["bull", "bear"],
            "contrarian": ["sideways"],
        }
        allowed = compatibility.get(strategy_type, ["bull", "bear", "sideways"])
        return current_regime in allowed


def test_regime_detection() -> None:
    """Teste básico de detecção de regime."""
    np.random.seed(42)
    bull = np.random.randn(500) * 0.015 + 0.001
    bear = np.random.randn(500) * 0.025 - 0.002
    side = np.random.randn(500) * 0.008
    all_returns = np.concatenate([bull, bear, side])

    if not _HAS_HMM:
        print("[SKIP] hmmlearn nao instalado")
        return

    detector = RegimeDetector(n_regimes=3)
    detector.fit(all_returns)
    regime, conf = detector.predict_current_regime(all_returns)
    print(f"[OK] Regime atual: {regime} (confianca: {conf:.2%})")
    trans = detector.get_regime_transitions()
    print(f"[OK] Matriz de transicao:\n{trans}")


if __name__ == "__main__":
    test_regime_detection()
