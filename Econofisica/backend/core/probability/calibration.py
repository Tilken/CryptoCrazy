"""
Calibração probabilística de trades.

Mede se as probabilidades preditas correspondem à realidade.
Quando dizemos P=0.7, ganhamos ~70% das vezes?

Métricas:
  Brier Score: MSE entre P(win) predito e resultado real [0,1] (menor = melhor)
  Calibration bins: win rate real por faixa de P predito
  ECE: Expected Calibration Error — desvio médio entre P e win rate real
  Skill Score: 1 - BS/BS_random (positivo = melhor que aleatório)
"""
import numpy as np


def brier_score(predictions: list, outcomes: list) -> float:
    """
    Brier Score = mean((P_pred - outcome)²)

    0.0 = perfeito
    0.25 = modelo aleatório (P=0.5 para tudo)
    1.0 = pior possível

    Args:
        predictions: Lista de P(win) preditos [0.0, 1.0]
        outcomes: Lista de resultados reais [0 = perda, 1 = ganho]

    Returns:
        Brier score [0.0, 1.0]
    """
    if not predictions or not outcomes:
        return 0.25

    p = np.array(predictions, dtype=float)
    y = np.array(outcomes, dtype=float)
    return float(np.mean((p - y) ** 2))


class ProbabilityCalibrator:
    """
    Mede e reporta calibração de probabilidades preditas.

    Uso:
        calibrator = ProbabilityCalibrator()
        result = calibrator.compute_calibration(predictions, outcomes)
        # result["brier_score"], result["ece"], result["bins"]
    """

    def compute_calibration(
        self,
        predictions: list,
        outcomes: list,
        n_bins: int = 10,
    ) -> dict:
        """
        Calcula todas as métricas de calibração.

        Args:
            predictions: Lista de P(win) preditos [0.0, 1.0]
            outcomes: Lista de resultados reais [0, 1]
            n_bins: Número de bins para o reliability diagram

        Returns:
            Dict com brier_score, ece, bins, skill_score, n_trades
        """
        if len(predictions) < 5:
            return {
                "brier_score": 0.25,
                "ece": 0.0,
                "bins": [],
                "skill_score": 0.0,
                "n_trades": len(predictions),
            }

        p = np.array(predictions, dtype=float)
        y = np.array(outcomes, dtype=float)

        bs = float(np.mean((p - y) ** 2))
        bs_random = float(np.mean((0.5 - y) ** 2))
        skill_score = float(1.0 - bs / bs_random) if bs_random > 0 else 0.0

        # Reliability diagram bins
        bins_data = []
        bin_edges = np.linspace(0, 1, n_bins + 1)

        total_ece = 0.0
        for i in range(n_bins):
            low, high = bin_edges[i], bin_edges[i + 1]
            mask = (p >= low) & (p < high)
            if i == n_bins - 1:
                mask = (p >= low) & (p <= high)

            count = int(mask.sum())
            if count == 0:
                continue

            p_mean = float(np.mean(p[mask]))
            win_rate = float(np.mean(y[mask]))
            total_ece += count * abs(p_mean - win_rate)

            bins_data.append({
                "p_mean": round(p_mean, 3),
                "win_rate": round(win_rate, 3),
                "count": count,
                "bin_low": round(float(low), 2),
                "bin_high": round(float(high), 2),
            })

        ece = total_ece / len(p) if len(p) > 0 else 0.0

        return {
            "brier_score": round(bs, 4),
            "ece": round(ece, 4),
            "bins": bins_data,
            "skill_score": round(skill_score, 4),
            "n_trades": len(predictions),
        }
