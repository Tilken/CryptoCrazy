"""
Portfolio Optimizer.

Calcula pesos otimos para um portfolio multi-moeda usando
retornos das equity curves das estrategias evoluidas.

Metodos:
- equal: 1/N (baseline)
- inverse_variance: peso ~ 1/variancia
- risk_parity: contribuicao de risco igual
- min_variance: Markowitz (minimiza variancia total)
"""
import logging
import numpy as np
from typing import Dict, List, Optional
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class PortfolioResult:
    """Resultado da otimizacao de portfolio."""
    weights: Dict[str, float]           # {symbol: weight}
    portfolio_sharpe: float
    portfolio_return: float             # Retorno anualizado
    portfolio_volatility: float         # Vol anualizada
    max_drawdown: float
    diversification_ratio: float        # > 1 = beneficio de diversificacao
    correlation_matrix: Dict[str, Dict[str, float]]  # Serializable


def compute_correlation_matrix(
    returns_dict: Dict[str, np.ndarray],
) -> np.ndarray:
    """
    Calcula matriz de correlacao entre retornos de multiplos ativos.

    Args:
        returns_dict: {symbol: array de retornos diarios}

    Returns:
        Matriz de correlacao NxN
    """
    symbols = list(returns_dict.keys())
    n = len(symbols)

    # Alinha tamanhos (usa o minimo)
    min_len = min(len(r) for r in returns_dict.values())
    if min_len < 10:
        return np.eye(n)

    matrix = np.column_stack([
        returns_dict[s][-min_len:] for s in symbols
    ])

    corr = np.corrcoef(matrix, rowvar=False)
    return corr


def compute_covariance_matrix(
    returns_dict: Dict[str, np.ndarray],
) -> np.ndarray:
    """Calcula matriz de covariancia."""
    symbols = list(returns_dict.keys())
    min_len = min(len(r) for r in returns_dict.values())
    if min_len < 10:
        return np.eye(len(symbols))

    matrix = np.column_stack([
        returns_dict[s][-min_len:] for s in symbols
    ])

    return np.cov(matrix, rowvar=False)


def optimize_equal(symbols: List[str]) -> Dict[str, float]:
    """1/N equal weight."""
    w = 1.0 / len(symbols)
    return {s: w for s in symbols}


def optimize_inverse_variance(
    returns_dict: Dict[str, np.ndarray],
) -> Dict[str, float]:
    """Peso inversamente proporcional a variancia."""
    symbols = list(returns_dict.keys())
    variances = []
    for s in symbols:
        r = returns_dict[s]
        v = np.var(r) if len(r) > 1 else 1.0
        variances.append(max(v, 1e-10))

    inv_var = [1.0 / v for v in variances]
    total = sum(inv_var)
    return {s: iv / total for s, iv in zip(symbols, inv_var)}


def _nearest_positive_definite(A: np.ndarray) -> np.ndarray:
    """Compute nearest positive-definite matrix (Higham 1988). P2 fix."""
    B = (A + A.T) / 2  # Symmetrize
    eigvals, eigvecs = np.linalg.eigh(B)
    # Clip negative eigenvalues to epsilon
    eigvals_clipped = np.maximum(eigvals, 1e-8)
    return eigvecs @ np.diag(eigvals_clipped) @ eigvecs.T


def optimize_risk_parity(
    returns_dict: Dict[str, np.ndarray],
    max_iter: int = 1000,
    tol: float = 1e-8,
) -> Dict[str, float]:
    """
    Risk parity: cada ativo contribui igualmente para o risco total.

    Usa algoritmo iterativo de Maillard, Roncalli & Teiletche (2010).
    P2 fix: uses Higham nearest PD matrix.
    P4 fix: convergence check with fallback.
    """
    symbols = list(returns_dict.keys())
    n = len(symbols)
    cov = compute_covariance_matrix(returns_dict)

    # P2 fix: Nearest positive-definite matrix (Higham 1988)
    cov = (cov + cov.T) / 2
    eigvals = np.linalg.eigvalsh(cov)
    if np.min(eigvals) < 1e-8:
        cov = _nearest_positive_definite(cov)

    w = np.ones(n) / n  # Inicia com equal weight

    converged = False
    for iteration in range(max_iter):
        w_prev = w.copy()
        sigma_w = cov @ w
        risk_contrib = w * sigma_w
        total_risk = np.sum(risk_contrib)

        if total_risk < 1e-10:
            break

        target_risk = total_risk / n
        # Atualiza pesos proporcionalmente ao gap
        for i in range(n):
            if sigma_w[i] > 1e-10:
                w[i] *= target_risk / risk_contrib[i]

        # Normaliza
        w_sum = np.sum(w)
        if w_sum > 1e-10:
            w /= w_sum

        # P4 fix: convergence check
        if np.max(np.abs(w - w_prev)) < tol:
            converged = True
            break

    if not converged:
        logger.warning(f"risk_parity did not converge in {max_iter} iterations, using equal weight")
        w = np.ones(n) / n

    return {s: float(w[i]) for i, s in enumerate(symbols)}


def optimize_min_variance(
    returns_dict: Dict[str, np.ndarray],
) -> Dict[str, float]:
    """
    Markowitz minimum variance portfolio.

    Minimiza w' * Cov * w sujeito a sum(w) = 1 e w >= 0.
    """
    from scipy.optimize import minimize

    symbols = list(returns_dict.keys())
    n = len(symbols)
    cov = compute_covariance_matrix(returns_dict)

    # P2 fix: Nearest positive-definite matrix (same as risk_parity)
    cov = (cov + cov.T) / 2
    eigvals = np.linalg.eigvalsh(cov)
    if np.min(eigvals) < 1e-8:
        cov = _nearest_positive_definite(cov)

    def objective(w):
        return float(w @ cov @ w)

    constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}]
    bounds = [(0.0, 1.0) for _ in range(n)]
    x0 = np.ones(n) / n

    result = minimize(
        objective, x0, method="SLSQP",
        bounds=bounds, constraints=constraints,
    )

    if result.success:
        w = result.x
    else:
        w = np.ones(n) / n
        logger.warning(f"Min-variance optimization failed: {result.message}")

    return {s: float(w[i]) for i, s in enumerate(symbols)}


def optimize_te_weighted(
    returns_dict: Dict[str, np.ndarray],
    te_matrix: Optional[Dict[str, Dict[str, float]]] = None,
) -> Dict[str, float]:
    """
    TE-weighted portfolio: overweight 'influencers', underweight 'followers'.

    Uses Transfer Entropy to identify leaders vs followers:
    - Leader score = outgoing_TE / incoming_TE
    - Starts from risk parity, then tilts 30% towards leaders.

    Falls back to risk parity if TE matrix is unavailable.
    """
    symbols = list(returns_dict.keys())
    n = len(symbols)

    # Base: risk parity
    base_weights = optimize_risk_parity(returns_dict)

    if te_matrix is None or len(te_matrix) < 2:
        return base_weights

    # Compute leader scores
    leader_scores = {}
    for s in symbols:
        outgoing = sum(te_matrix.get(s, {}).get(t, 0.0) for t in symbols if t != s)
        incoming = sum(te_matrix.get(t, {}).get(s, 0.0) for t in symbols if t != s)
        leader_scores[s] = outgoing / max(incoming, 1e-6)

    # Tilt towards leaders (30% max tilt)
    total_score = sum(leader_scores.values())
    if total_score < 1e-10:
        return base_weights

    for s in symbols:
        tilt = leader_scores[s] / (total_score / n)
        base_weights[s] *= (0.7 + 0.3 * tilt)

    # Renormalize
    total = sum(base_weights.values())
    if total < 1e-10:
        return {s: 1.0 / n for s in symbols}
    return {s: round(w / total, 4) for s, w in base_weights.items()}


def build_portfolio(
    returns_dict: Dict[str, np.ndarray],
    method: str = "risk_parity",
    capital: float = 1000.0,
    periods_per_year: int = 252,
    te_matrix: Optional[Dict[str, Dict[str, float]]] = None,
) -> PortfolioResult:
    """
    Constroi portfolio otimizado a partir de retornos por ativo.

    Args:
        returns_dict: {symbol: array de retornos}
        method: "equal" | "inverse_variance" | "risk_parity" | "min_variance"
        capital: Capital total
        periods_per_year: Para anualizacao

    Returns:
        PortfolioResult com pesos, metricas e correlacao
    """
    symbols = list(returns_dict.keys())
    n = len(symbols)

    if n == 0:
        return PortfolioResult(
            weights={}, portfolio_sharpe=0.0, portfolio_return=0.0,
            portfolio_volatility=0.0, max_drawdown=0.0,
            diversification_ratio=1.0, correlation_matrix={},
        )

    if n == 1:
        s = symbols[0]
        r = returns_dict[s]
        sharpe = _sharpe(r, periods_per_year)
        return PortfolioResult(
            weights={s: 1.0},
            portfolio_sharpe=sharpe,
            portfolio_return=float(np.mean(r) * periods_per_year) if len(r) > 0 else 0.0,
            portfolio_volatility=float(np.std(r) * np.sqrt(periods_per_year)) if len(r) > 1 else 0.0,
            max_drawdown=_max_dd_from_returns(r),
            diversification_ratio=1.0,
            correlation_matrix={s: {s: 1.0}},
        )

    # Otimiza pesos
    if method == "equal":
        weights = optimize_equal(symbols)
    elif method == "inverse_variance":
        weights = optimize_inverse_variance(returns_dict)
    elif method == "min_variance":
        weights = optimize_min_variance(returns_dict)
    elif method == "te_weighted":
        weights = optimize_te_weighted(returns_dict, te_matrix=te_matrix)
    else:  # risk_parity (default)
        weights = optimize_risk_parity(returns_dict)

    # Calcula metricas do portfolio combinado
    min_len = min(len(r) for r in returns_dict.values())
    w_arr = np.array([weights[s] for s in symbols])
    returns_matrix = np.column_stack([
        returns_dict[s][-min_len:] for s in symbols
    ])
    portfolio_returns = returns_matrix @ w_arr

    p_sharpe = _sharpe(portfolio_returns, periods_per_year)
    p_return = float(np.mean(portfolio_returns) * periods_per_year) if len(portfolio_returns) > 0 else 0.0
    p_vol = float(np.std(portfolio_returns) * np.sqrt(periods_per_year)) if len(portfolio_returns) > 1 else 0.0
    p_dd = _max_dd_from_returns(portfolio_returns)

    # Diversification ratio: sum(wi * sigma_i) / sigma_portfolio
    individual_vols = np.array([np.std(returns_dict[s][-min_len:]) for s in symbols])
    weighted_vol_sum = float(np.sum(w_arr * individual_vols))
    port_vol = np.std(portfolio_returns)
    div_ratio = weighted_vol_sum / port_vol if port_vol > 1e-10 else 1.0

    # Correlacao matrix serializable
    corr = compute_correlation_matrix(returns_dict)
    corr_dict = {}
    for i, si in enumerate(symbols):
        corr_dict[si] = {}
        for j, sj in enumerate(symbols):
            corr_dict[si][sj] = round(float(corr[i][j]), 4)

    # P5 fix: ensure weights always sum to 1.0
    total_w = sum(weights.values())
    if abs(total_w - 1.0) > 0.01:
        logger.warning(f"Portfolio weights sum={total_w:.4f}, normalizing")
        weights = {k: v / total_w for k, v in weights.items()}

    return PortfolioResult(
        weights={s: round(w, 4) for s, w in weights.items()},
        portfolio_sharpe=round(p_sharpe, 4),
        portfolio_return=round(p_return, 4),
        portfolio_volatility=round(p_vol, 4),
        max_drawdown=round(p_dd, 4),
        diversification_ratio=round(float(div_ratio), 4),
        correlation_matrix=corr_dict,
    )


def _sharpe(returns: np.ndarray, periods_per_year: int = 252) -> float:
    if len(returns) < 2:
        return 0.0
    std = np.std(returns, ddof=1)
    if std < 1e-10:
        return 0.0
    return float((np.mean(returns) / std) * np.sqrt(periods_per_year))


def _max_dd_from_returns(returns: np.ndarray) -> float:
    if len(returns) == 0:
        return 0.0
    equity = np.cumprod(1 + returns)
    peak = np.maximum.accumulate(equity)
    dd = (peak - equity) / np.where(peak > 0, peak, 1.0) * 100
    return float(np.max(dd))
