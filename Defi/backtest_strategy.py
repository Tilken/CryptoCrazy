"""
backtest_strategy.py - Backtest da estratégia Delta Neutra (Pool V3 + Short).

Arquiteto de Software Financeiro
Dependências: pandas, matplotlib, data_loader (CSV), uniswap_math (UniswapPosition).
"""

from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from uniswap_math import UniswapPosition


# Constantes do backtest
DEFI_DIR = Path(__file__).resolve().parent
CSV_PATH = DEFI_DIR / "eth_historical_1h.csv"
DEFI_LLAMA_CSV = DEFI_DIR / "defi_llama_pool_data.csv"

INITIAL_CAPITAL_TOTAL = 2000.0
POOL_CAPITAL = 1000.0
COLLATERAL_CASH = 1000.0
RANGE_PCT = 0.10  # Range ±10% em torno do preço
# Funding 10% a.a. → por hora: 0.10 / (365 * 24) ≈ 1.14e-5
FUNDING_RATE_PER_HOUR = 0.10 / (365 * 24)
GAS_COST_REBALANCE = 0.50
# Fee da pool Uniswap V3 USDC/WETH 0.05% (alinhado ao DeFi Llama)
POOL_FEE_TIER = 0.0005
# TVL fallback quando não usar DeFi Llama (USD)
DEFAULT_TVL_USD = 500_000_000


def _price_in_range(price: float, lower: float, upper: float) -> bool:
    """True se price está dentro de [lower, upper] (inclusive)."""
    return lower <= price <= upper


def calculate_hurst(series: np.ndarray | pd.Series) -> float:
    """
    Calcula o expoente de Hurst via método R/S sobre RETORNOS LOGARÍTMICOS.
    Preços são convertidos em log_returns = np.diff(np.log(series)); R/S é aplicado aos returns.
    H > 0.5: tendência; H < 0.5: reversão à média; H = 0.5: passeio aleatório.
    Se a série tiver < 101 preços (100 returns), retorna 0.5 (neutro).
    """
    arr = np.asarray(series, dtype=float)
    arr = arr[~np.isnan(arr)]
    if len(arr) < 2:
        return 0.5
    # Conversão para retornos logarítmicos (evita Hurst espuriamente alto em preços)
    log_returns = np.diff(np.log(arr))
    n = len(log_returns)
    if n < 100:
        return 0.5
    arr = log_returns
    # Lags: potências de 2 para regressão R/S
    max_lag = min(n // 2, 128)
    lags = [2, 4, 8, 16, 32, 64, 128]
    lags = [x for x in lags if 2 <= x <= max_lag]
    if len(lags) < 2:
        lags = list(range(2, min(20, max_lag + 1), 2))
    log_n = []
    log_rs = []
    for lag in lags:
        if lag >= n // 2:
            continue
        n_blocks = n // lag
        if n_blocks < 2:
            continue
        rs_list = []
        for b in range(n_blocks):
            start = b * lag
            block = arr[start : start + lag]
            if len(block) < 2:
                continue
            mean_b = np.mean(block)
            y = np.cumsum(block - mean_b)
            R = np.max(y) - np.min(y)
            S = np.std(block)
            if S <= 0 or np.isnan(S):
                continue
            rs_list.append(R / S)
        if rs_list:
            log_n.append(np.log(lag))
            log_rs.append(np.log(np.mean(rs_list)))
    if len(log_n) < 2:
        return 0.5
    slope = np.polyfit(log_n, log_rs, 1)[0]
    return float(np.clip(slope, 0.0, 1.0))


def _load_defi_llama_lookup() -> pd.DataFrame | None:
    """
    Carrega defi_llama_pool_data.csv e retorna DataFrame com coluna Date (só dia)
    e TVL_USD, Estimated_Volume_USD. Retorna None se arquivo não existir.
    """
    if not DEFI_LLAMA_CSV.exists():
        return None
    d = pd.read_csv(DEFI_LLAMA_CSV)
    d["Date"] = pd.to_datetime(d["Date"]).dt.normalize().dt.date
    d = d.rename(columns={"Estimated_Volume_USD": "Volume_Daily_USD"})
    return d[["Date", "TVL_USD", "Volume_Daily_USD"]].drop_duplicates(subset=["Date"], keep="last")


def _out_of_range_with_buffer(
    price: float,
    lower: float,
    upper: float,
    buffer: float,
) -> bool:
    """
    True se o preço exceder o range em mais de buffer (ex: 2%).
    Abaixo: price < lower * (1 - buffer). Acima: price > upper * (1 + buffer).
    """
    if price <= lower * (1 - buffer):
        return True
    if price >= upper * (1 + buffer):
        return True
    return False


def run_backtest(
    df: pd.DataFrame,
    df_llama: pd.DataFrame | None = None,
    hurst_window: int = 200,
    hurst_threshold: float = 0.65,
    rebalance_buffer: float = 0.03,
    cooldown_hours: int = 24,
) -> tuple[pd.Series, pd.Series, pd.Series, int, pd.Series]:
    """
    Itera hora a hora pelo DataFrame. Retorna:
    (series_nlv_delta_neutra, series_nlv_long_only, series_buy_hold, num_rebalances, series_hurst).
    Dupla simulação: Delta Neutra (Pool + Short, funding 10% a.a.) e Smart LP Long-Only (Pool sem hedge).
    Rebalanceia só se: (preço fora do range com buffer) E (Hurst > threshold) E (cooldown passou).
    """
    if df.empty or "Close" not in df.columns or "Volume" not in df.columns:
        raise ValueError("DataFrame deve ter colunas 'Close' e 'Volume'")

    close = df["Close"].astype(float)
    volume = df["Volume"].astype(float)

    # Merge com DeFi Llama por data (uma linha por dia)
    use_llama = df_llama is not None and not df_llama.empty
    if use_llama:
        df_dates = pd.to_datetime(df["Date"]).dt.normalize().dt.date
        df_with_date = pd.DataFrame({"Close": close, "Volume": volume, "_date": df_dates}, index=df.index)
        merged = df_with_date.merge(
            df_llama,
            left_on="_date",
            right_on="Date",
            how="left",
            suffixes=("", "_llama"),
        )
        tvl_per_row = merged["TVL_USD"].fillna(DEFAULT_TVL_USD).astype(float)
        vol_daily = merged["Volume_Daily_USD"].fillna(0).astype(float)
        volume_hourly = (vol_daily / 24.0).values  # volume por hora = volume diário / 24
    else:
        tvl_per_row = None
        volume_hourly = None

    # Estado inicial: primeira linha
    first_price = close.iloc[0]
    lower_price = first_price * (1 - RANGE_PCT)
    upper_price = first_price * (1 + RANGE_PCT)

    # Curva A: Delta Neutra (Pool $1000 + Short + Colateral $1000)
    pool = UniswapPosition(first_price, lower_price, upper_price, POOL_CAPITAL)
    eth_in_pool, _ = pool.get_token_amounts(first_price)
    short_position_eth = eth_in_pool
    short_entry_price = first_price
    cash = COLLATERAL_CASH

    # Curva B: Smart LP Long-Only (Pool $2000, sem short)
    pool_lo = UniswapPosition(first_price, lower_price, upper_price, INITIAL_CAPITAL_TOTAL)
    cash_lo = 0.0

    nlv_list = []
    nlv_lo_list = []
    hurst_list = []
    num_rebalances = 0
    last_rebalance_hour = -10**9
    close_values = close.values

    for i in range(len(df)):
        price = close.iloc[i]
        if use_llama:
            vol = volume_hourly[i] if volume_hourly is not None else 0.0
            tvl_usd = float(tvl_per_row.iloc[i]) if tvl_per_row is not None else DEFAULT_TVL_USD
        else:
            vol = volume.iloc[i]
            if vol != vol:
                vol = 0.0
            tvl_usd = DEFAULT_TVL_USD

        # Hurst sobre retornos log das últimas hurst_window horas de close
        start = max(0, i - hurst_window + 1)
        window_closes = close_values[start : i + 1]
        hurst_val = calculate_hurst(window_closes)
        hurst_list.append(hurst_val)

        # 1) Receita de fees (ambas as estratégias)
        fee_income = pool.estimate_fee_income(
            vol, pool_fee_tier=POOL_FEE_TIER, tvl_estimado_usd=tvl_usd
        )
        cash += fee_income
        # Long-Only: pool 2x maior → fees ~2x (mesmo TVL)
        fee_income_lo = pool_lo.estimate_fee_income(
            vol, pool_fee_tier=POOL_FEE_TIER, tvl_estimado_usd=tvl_usd
        )
        cash_lo += fee_income_lo

        # 2) Custo de funding (apenas Delta Neutra)
        short_notional = short_position_eth * price
        funding_cost = FUNDING_RATE_PER_HOUR * short_notional
        cash -= funding_cost

        # 3) Rebalanceamento (mesmo gatilho para ambas)
        out_of_range = not _price_in_range(price, pool.lower_price, pool.upper_price)
        beyond_buffer = _out_of_range_with_buffer(
            price, pool.lower_price, pool.upper_price, rebalance_buffer
        )
        cooldown_ok = (i - last_rebalance_hour) >= cooldown_hours
        if out_of_range and beyond_buffer and hurst_val > hurst_threshold and cooldown_ok:
            # --- Delta Neutra: fechar pool + short, gás, reabrir
            pool_value_out = pool.calculate_current_value(price)
            cash += pool_value_out
            short_pnl = (short_entry_price - price) * short_position_eth
            cash += short_pnl
            cash -= GAS_COST_REBALANCE
            num_rebalances += 1
            last_rebalance_hour = i
            lower_price = price * (1 - RANGE_PCT)
            upper_price = price * (1 + RANGE_PCT)
            pool = UniswapPosition(price, lower_price, upper_price, POOL_CAPITAL)
            cash -= POOL_CAPITAL
            eth_in_pool, _ = pool.get_token_amounts(price)
            short_position_eth = eth_in_pool
            short_entry_price = price

            # --- Long-Only: fechar pool, gás, reabrir com $2000
            pool_lo_value_out = pool_lo.calculate_current_value(price)
            cash_lo += pool_lo_value_out - GAS_COST_REBALANCE
            pool_lo = UniswapPosition(price, lower_price, upper_price, INITIAL_CAPITAL_TOTAL)
            cash_lo -= INITIAL_CAPITAL_TOTAL

        # 4) Equity de cada estratégia
        pool_value = pool.calculate_current_value(price)
        short_pnl_mtm = (short_entry_price - price) * short_position_eth
        nlv_list.append(pool_value + cash + short_pnl_mtm)
        nlv_lo_list.append(pool_lo.calculate_current_value(price) + cash_lo)

    series_nlv = pd.Series(nlv_list, index=df.index)
    series_nlv_lo = pd.Series(nlv_lo_list, index=df.index)
    series_hurst = pd.Series(hurst_list, index=df.index)
    initial_eth_amount = INITIAL_CAPITAL_TOTAL / close.iloc[0]
    series_buy_hold = initial_eth_amount * close
    series_buy_hold.index = df.index
    return series_nlv, series_nlv_lo, series_buy_hold, num_rebalances, series_hurst


def main() -> None:
    # Carregar CSV gerado pelo data_loader
    if not CSV_PATH.exists():
        raise FileNotFoundError(
            f"CSV não encontrado: {CSV_PATH}. Execute data_loader.py primeiro."
        )
    df = pd.read_csv(CSV_PATH)
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.sort_values("Date").reset_index(drop=True)

    # Carregar dados DeFi Llama (TVL + volume diário) se existir
    df_llama = _load_defi_llama_lookup()
    if df_llama is not None:
        print("Usando dados DeFi Llama (TVL e volume da pool 0.05% Arbitrum) para fees.")
    else:
        print("defi_llama_pool_data.csv não encontrado; usando TVL fixo e volume do yfinance.")

    # Rodar backtest A/B (Delta Neutra + Smart LP Long-Only, funding 10% a.a.)
    nlv, nlv_lo, buy_hold, num_rebalances, series_hurst = run_backtest(
        df,
        df_llama=df_llama,
        hurst_window=200,
        hurst_threshold=0.65,
        rebalance_buffer=0.03,
        cooldown_hours=24,
    )

    # Retornos das três estratégias
    nlv_start = nlv.iloc[0]
    nlv_end = nlv.iloc[-1]
    nlv_lo_start = nlv_lo.iloc[0]
    nlv_lo_end = nlv_lo.iloc[-1]
    bh_start = buy_hold.iloc[0]
    bh_end = buy_hold.iloc[-1]
    ret_delta_neutra_pct = (nlv_end - nlv_start) / nlv_start * 100
    ret_long_only_pct = (nlv_lo_end - nlv_lo_start) / nlv_lo_start * 100
    ret_buy_hold_pct = (bh_end - bh_start) / bh_start * 100
    hurst_mean = float(series_hurst.mean())

    # Gráfico: três curvas de equity + Hurst (2 subplots)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), sharex=True, height_ratios=[1.2, 0.8])
    dates = df["Date"]

    ax1.plot(dates, nlv.values, color="blue", linewidth=0.8, alpha=0.9, label="Delta Neutra (Funding 10%)")
    ax1.plot(dates, nlv_lo.values, color="green", linewidth=0.8, alpha=0.9, label="Smart LP Long-Only (Sem Hedge)")
    ax1.plot(dates, buy_hold.values, color="orange", linewidth=0.8, alpha=0.9, label="Buy & Hold ETH")
    ax1.set_ylabel("Valor (USD)")
    ax1.set_title("Teste A/B: Delta Neutra vs Smart LP Long-Only vs Buy & Hold | ETH-USD 1h")
    ax1.legend(loc="upper left")
    ax1.grid(True, alpha=0.3)

    ax2.plot(dates, series_hurst.values, color="green", linewidth=0.6, alpha=0.9, label="Hurst")
    ax2.axhline(y=0.65, color="red", linestyle="--", linewidth=1, label="Gatilho (0.65)")
    ax2.set_xlabel("Data")
    ax2.set_ylabel("Hurst")
    ax2.set_ylim(0, 1)
    ax2.legend(loc="upper right")
    ax2.grid(True, alpha=0.3)

    fig.tight_layout()
    out_path = DEFI_DIR / "backtest_delta_neutra.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Gráfico salvo: {out_path}")

    # Console: retornos das três estratégias
    print("\n" + "=" * 60)
    print("  RESULTADOS DO BACKTEST (TESTE A/B)")
    print("=" * 60)
    print(f"  Retorno Total - Delta Neutra (Funding 10%):  {ret_delta_neutra_pct:+.2f}%")
    print(f"  Retorno Total - Smart LP Long-Only:         {ret_long_only_pct:+.2f}%")
    print(f"  Retorno Total - Buy & Hold ETH:             {ret_buy_hold_pct:+.2f}%")
    print(f"  Número total de Rebalanceamentos:          {num_rebalances}")
    print(f"  Média do Hurst (simulação):                 {hurst_mean:.4f}")
    print("=" * 60)
    print(f"  Delta Neutra:  ${nlv_start:,.2f}  ->  ${nlv_end:,.2f}")
    print(f"  Long-Only:     ${nlv_lo_start:,.2f}  ->  ${nlv_lo_end:,.2f}")
    print(f"  Buy & Hold:    ${bh_start:,.2f}  ->  ${bh_end:,.2f}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
