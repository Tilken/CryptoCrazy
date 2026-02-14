"""
src/predictive_model.py - Simulação de Monte Carlo para projeção de LP (30 dias).

Risco Quantitativo (FRM): Probability of Profit, VaR 95%, Expected Return.
GBM (μ=0) + simulação da estratégia (range, IL, fees, gas).
"""

from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from config import (
    CANDIDATES_CSV,
    DAYS_PER_YEAR,
    INITIAL_CAPITAL,
    GAS_COST_REBALANCE,
    OUTPUT_DIR,
)
from src.data_engine import fetch_pair_data


# --- Parâmetros da simulação ---
N_PATHS = 10_000
FORECAST_DAYS = 30
HOURS_PER_DAY = 24
LOOKBACK_HOURS = 30 * HOURS_PER_DAY  # 30 dias para volatilidade
DRIFT_MU = 0.0  # Conservador: preço lateral
DEFAULT_RANGE_PCT = 0.10  # ±10%


def _daily_volatility_from_hourly(close: pd.Series, lookback_hours: int = LOOKBACK_HOURS) -> float:
    """
    Volatilidade diária (anualizada) a partir dos log returns horários recentes.
    sigma_hourly = std(log returns), sigma_annual = sigma_hourly * sqrt(365 * 24).
    """
    if close is None or len(close) < 2:
        return 0.20  # fallback 20% vol
    n = min(lookback_hours, len(close) - 1)
    recent = close.iloc[-n - 1 :].astype(float)
    recent = recent.replace(0, np.nan).ffill().bfill()
    log_ret = np.diff(np.log(recent.values))
    log_ret = log_ret[~np.isnan(log_ret)]
    if len(log_ret) < 10:
        return 0.20
    sigma_hourly = np.std(log_ret)
    sigma_annual = sigma_hourly * np.sqrt(DAYS_PER_YEAR * HOURS_PER_DAY)
    return float(max(1e-6, sigma_annual))


def _gbm_paths(
    S0: float,
    sigma_annual: float,
    T_years: float,
    n_days: int,
    n_paths: int,
    mu: float = DRIFT_MU,
    seed: Optional[int] = None,
) -> np.ndarray:
    """
    Gera n_paths caminhos de preço para n_days (passos diários).
    S_t = S_0 * exp((mu - 0.5*sigma^2)*t + sigma*W_t).
    Retorna array (n_paths, n_days+1) com S0 na coluna 0.
    """
    if seed is not None:
        np.random.seed(seed)
    dt = T_years / n_days
    sqrt_dt = np.sqrt(dt)
    drift = (mu - 0.5 * sigma_annual**2) * dt
    paths = np.zeros((n_paths, n_days + 1))
    paths[:, 0] = S0
    for i in range(1, n_days + 1):
        Z = np.random.standard_normal(n_paths)
        paths[:, i] = paths[:, i - 1] * np.exp(drift + sigma_annual * sqrt_dt * Z)
    return paths


def _il_value_ratio(r: float) -> float:
    """Valor da posição LP (50/50) vs HODL: 2*sqrt(r)/(1+r), r = S_current/S0."""
    if r <= 0:
        return 0.0
    return 2.0 * np.sqrt(r) / (1.0 + r)


def _simulate_path_pnl(
    path: np.ndarray,
    S0: float,
    lower: float,
    upper: float,
    capital: float,
    apy_pct: float,
    gas: float,
) -> float:
    """
    Para um caminho de preços (array de tamanho n_days+1), calcula o PnL final.
    - Se preço sai do range: valor = capital * IL_ratio + fees - gas.
    - Se fica no range os 30 dias: valor = capital * IL_ratio(S_30/S0) + fees.
    """
    n_days = len(path) - 1
    daily_fee = capital * (apy_pct / 100.0) / DAYS_PER_YEAR
    fees_accumulated = 0.0
    for i in range(1, n_days + 1):
        price = path[i]
        if price < lower or price > upper:
            r = price / S0
            value = capital * _il_value_ratio(r)
            return value + fees_accumulated - capital - gas
        fees_accumulated += daily_fee
    # Fim dos 30 dias: valor da posição pelo preço final
    r_final = path[-1] / S0
    value_final = capital * _il_value_ratio(r_final)
    return value_final + fees_accumulated - capital


def run_monte_carlo(
    df: pd.DataFrame,
    apy_pct: float = 20.0,
    range_pct: float = DEFAULT_RANGE_PCT,
    capital: float = INITIAL_CAPITAL,
    gas: float = GAS_COST_REBALANCE,
    n_paths: int = N_PATHS,
    n_days: int = FORECAST_DAYS,
    seed: Optional[int] = 42,
) -> tuple[np.ndarray, float, float, float, float]:
    """
    Executa a simulação de Monte Carlo.
    Retorna: (pnl_array, S0, sigma_annual, PoP, VaR95, expected_return_pct).
    """
    if df is None or df.empty or "Close" not in df.columns:
        raise ValueError("DataFrame deve ter coluna Close (razão de preço).")
    close = df["Close"].astype(float)
    S0 = float(close.iloc[-1])
    if S0 <= 0:
        S0 = float(close.iloc[0]) if close.iloc[0] > 0 else 1.0

    sigma_annual = _daily_volatility_from_hourly(close, LOOKBACK_HOURS)
    T_years = n_days / DAYS_PER_YEAR

    paths = _gbm_paths(S0, sigma_annual, T_years, n_days, n_paths, mu=DRIFT_MU, seed=seed)
    lower = S0 * (1 - range_pct)
    upper = S0 * (1 + range_pct)

    pnl_list = []
    for p in range(n_paths):
        pnl = _simulate_path_pnl(
            paths[p], S0, lower, upper, capital, apy_pct, gas
        )
        pnl_list.append(pnl)
    pnl_array = np.array(pnl_list)
    return_pct = (pnl_array / capital) * 100.0

    pop = float(np.mean(pnl_array > 0)) * 100.0
    var95 = float(np.percentile(return_pct, 5))  # 5º percentil (pior 5%)
    expected_return_pct = float(np.mean(return_pct))

    return return_pct, S0, sigma_annual, pop, var95, expected_return_pct


def plot_histogram_and_metrics(
    return_pct: np.ndarray,
    symbol: str,
    pop: float,
    var95: float,
    expected_return_pct: float,
    output_path: Path,
) -> None:
    """Histograma de PnL (Retorno %) e métricas de decisão."""
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.hist(
        return_pct,
        bins=80,
        color="#3498db",
        alpha=0.7,
        edgecolor="white",
        linewidth=0.3,
    )
    ax.axvline(0, color="black", linewidth=1.5, linestyle="-")
    ax.axvline(expected_return_pct, color="#2ecc71", linewidth=1.2, linestyle="--", label=f"E[Retorno] = {expected_return_pct:.2f}%")
    ax.axvline(var95, color="#e74c3c", linewidth=1.2, linestyle="--", label=f"VaR 95% = {var95:.2f}%")
    ax.set_xlabel("Retorno (%)", fontsize=11)
    ax.set_ylabel("Frequência", fontsize=11)
    ax.set_title(f"Monte Carlo LP — {symbol} | 10.000 caminhos, 30 dias | PoP = {pop:.1f}%", fontsize=12, fontweight="bold")
    ax.legend(loc="upper right", fontsize=9)
    ax.grid(True, alpha=0.3, linestyle="--")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()


def load_candidates() -> pd.DataFrame:
    """Carrega top_candidates.csv."""
    if not CANDIDATES_CSV.exists():
        return pd.DataFrame()
    return pd.read_csv(CANDIDATES_CSV)


def run_for_pair(
    symbol: str,
    ticker_a: str,
    ticker_b: str,
    apy_pct: float,
    range_pct: float = DEFAULT_RANGE_PCT,
    n_paths: int = N_PATHS,
) -> Optional[dict]:
    """
    Roda Monte Carlo para um par. Retorna dict com return_pct, S0, sigma_annual, PoP, VaR95, expected_return_pct
    ou None se falhar.
    """
    df = fetch_pair_data(ticker_a, ticker_b)
    if df is None or len(df) < LOOKBACK_HOURS:
        return None
    try:
        return_pct, S0, sigma_annual, pop, var95, expected_return_pct = run_monte_carlo(
            df, apy_pct=apy_pct, range_pct=range_pct, capital=INITIAL_CAPITAL, n_paths=n_paths
        )
        return {
            "return_pct": return_pct,
            "S0": S0,
            "sigma_annual": sigma_annual,
            "PoP": pop,
            "VaR95": var95,
            "expected_return_pct": expected_return_pct,
            "symbol": symbol,
        }
    except Exception:
        return None


if __name__ == "__main__":
    import sys

    _PROJECT_ROOT = Path(__file__).resolve().parent.parent
    if str(_PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(_PROJECT_ROOT))

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    candidates = load_candidates()
    if candidates.empty:
        print("top_candidates.csv não encontrado. Use market_scanner.py primeiro.")
        sys.exit(1)

    symbols = candidates["Symbol"].unique().tolist()
    print("=== Monte Carlo — Projeção LP 30 dias ===\n")
    print("Pares disponíveis (top_candidates.csv):")
    for i, sym in enumerate(symbols, 1):
        print(f"  {i}. {sym}")
    default_choice = str(symbols.index("WETH-LINK") + 1) if "WETH-LINK" in symbols else "1"
    if len(sys.argv) > 1:
        arg = sys.argv[1].strip()
        if arg in symbols:
            selected_symbol = arg
        elif arg.isdigit() and 1 <= int(arg) <= len(symbols):
            selected_symbol = symbols[int(arg) - 1]
        else:
            selected_symbol = "WETH-LINK" if "WETH-LINK" in symbols else symbols[0]
    else:
        try:
            choice = input(f"\nEscolha o número do par (ou Enter para padrão): ").strip() or default_choice
            idx = int(choice)
            selected_symbol = symbols[idx - 1] if 1 <= idx <= len(symbols) else symbols[0]
        except (ValueError, IndexError, EOFError):
            selected_symbol = "WETH-LINK" if "WETH-LINK" in symbols else symbols[0]

    row = candidates[candidates["Symbol"] == selected_symbol].iloc[0]
    ticker_a = str(row["Yahoo_Ticker_A"]).strip()
    ticker_b = str(row["Yahoo_Ticker_B"]).strip()
    apy_pct = float(row["APY"])
    print(f"\nPar selecionado: {selected_symbol} | APY {apy_pct:.2f}%")
    print("Carregando dados e rodando 10.000 caminhos (30 dias)...")

    result = run_for_pair(selected_symbol, ticker_a, ticker_b, apy_pct, range_pct=DEFAULT_RANGE_PCT, n_paths=N_PATHS)
    if result is None:
        print("Falha ao carregar dados ou rodar simulação.")
        sys.exit(1)

    ret = result["return_pct"]
    pop = result["PoP"]
    var95 = result["VaR95"]
    exp_ret = result["expected_return_pct"]
    S0 = result["S0"]
    sigma = result["sigma_annual"]

    print("\n--- Métricas de Decisão ---")
    print(f"  Probability of Profit (PoP):  {pop:.1f}%")
    print(f"  Value at Risk (VaR 95%):      {var95:.2f}%")
    print(f"  Expected Return (média):      {exp_ret:.2f}%")
    print(f"  Preço atual (razão S0):       {S0:.4f}")
    print(f"  Volatilidade anual (sigma):   {sigma:.2%}")

    plot_histogram_and_metrics(
        ret, selected_symbol, pop, var95, exp_ret,
        OUTPUT_DIR / "monte_carlo_pnl_histogram.png",
    )
    print(f"\nHistograma salvo: {OUTPUT_DIR / 'monte_carlo_pnl_histogram.png'}")
    print("\nConcluído.")
