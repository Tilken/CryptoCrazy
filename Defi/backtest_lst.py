"""
backtest_lst.py - Backtest LP wstETH/WETH (pares correlacionados) vs Hold wstETH.

Estratégia Long-Only na razão wstETH/ETH: sem short, range agressivo 0.5%.
Cenário: LP wstETH/ETH vs Hold wstETH. Esperado: equity sobe com baixo drawdown (yield farming real).
"""

from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from uniswap_math import UniswapPosition

DEFI_DIR = Path(__file__).resolve().parent
CSV_RATIO_PATH = DEFI_DIR / "lst_ratio_1h.csv"
DEFI_LLAMA_LST_CSV = DEFI_DIR / "defi_llama_lst_pool_data.csv"

INITIAL_CAPITAL = 2000.0
RANGE_PCT = 0.005  # 0.5% (agressivo; ativos correlacionados)
GAS_COST_REBALANCE = 0.50
POOL_FEE_TIER = 0.0001  # 0.01% (ou 0.0005 para 0.05%)
DEFAULT_TVL_USD = 50_000_000
HURST_WINDOW = 200
HURST_THRESHOLD = 0.60
REBALANCE_BUFFER = 0.02
COOLDOWN_HOURS = 24


def _price_in_range(price: float, lower: float, upper: float) -> bool:
    return lower <= price <= upper


def _out_of_range_with_buffer(price: float, lower: float, upper: float, buffer: float) -> bool:
    if price <= lower * (1 - buffer):
        return True
    if price >= upper * (1 + buffer):
        return True
    return False


def calculate_hurst(series: np.ndarray | pd.Series) -> float:
    arr = np.asarray(series, dtype=float)
    arr = arr[~np.isnan(arr)]
    if len(arr) < 2:
        return 0.5
    log_returns = np.diff(np.log(arr))
    n = len(log_returns)
    if n < 100:
        return 0.5
    arr = log_returns
    max_lag = min(n // 2, 128)
    lags = [2, 4, 8, 16, 32, 64, 128]
    lags = [x for x in lags if 2 <= x <= max_lag]
    if len(lags) < 2:
        lags = list(range(2, min(20, max_lag + 1), 2))
    log_n, log_rs = [], []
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


def _load_defi_llama_lst() -> pd.DataFrame | None:
    if not DEFI_LLAMA_LST_CSV.exists():
        return None
    d = pd.read_csv(DEFI_LLAMA_LST_CSV)
    d["Date"] = pd.to_datetime(d["Date"]).dt.normalize().dt.date
    d = d.rename(columns={"Estimated_Volume_USD": "Volume_Daily_USD"})
    return d[["Date", "TVL_USD", "Volume_Daily_USD"]].drop_duplicates(subset=["Date"], keep="last")


def run_backtest(
    df: pd.DataFrame,
    df_llama: pd.DataFrame | None = None,
) -> tuple[pd.Series, pd.Series, int, pd.Series]:
    """
    Backtest Long-Only LP na razão wstETH/ETH (sem short).
    Retorna: (series_lp, series_hold_wsteth, num_rebalances, series_hurst).
    """
    if df.empty or "Close" not in df.columns:
        raise ValueError("DataFrame deve ter coluna 'Close' (razão wstETH/ETH).")
    close = df["Close"].astype(float)
    volume = df["Volume"].astype(float) if "Volume" in df.columns else pd.Series(0.0, index=df.index)
    wsteth_usd = df["wstETH_Close_USD"].astype(float) if "wstETH_Close_USD" in df.columns else close  # fallback

    use_llama = df_llama is not None and not df_llama.empty
    if use_llama:
        df_dates = pd.to_datetime(df["Date"]).dt.normalize().dt.date
        merged = pd.DataFrame({"Close": close, "Volume": volume, "_date": df_dates}, index=df.index).merge(
            df_llama, left_on="_date", right_on="Date", how="left"
        )
        tvl_per_row = merged["TVL_USD"].fillna(DEFAULT_TVL_USD).astype(float)
        volume_hourly = (merged["Volume_Daily_USD"].fillna(0).astype(float) / 24.0).values
    else:
        tvl_per_row = None
        volume_hourly = None

    first_price = close.iloc[0]
    lower_price = first_price * (1 - RANGE_PCT)
    upper_price = first_price * (1 + RANGE_PCT)

    pool = UniswapPosition(first_price, lower_price, upper_price, INITIAL_CAPITAL)
    cash = 0.0

    lp_list = []
    hurst_list = []
    num_rebalances = 0
    last_rebalance_hour = -10**9
    close_values = close.values

    for i in range(len(df)):
        price = close.iloc[i]
        vol = volume_hourly[i] if use_llama and volume_hourly is not None else float(volume.iloc[i]) if i < len(volume) else 0.0
        if vol != vol:
            vol = 0.0
        tvl_usd = float(tvl_per_row.iloc[i]) if use_llama and tvl_per_row is not None else DEFAULT_TVL_USD

        start = max(0, i - HURST_WINDOW + 1)
        hurst_val = calculate_hurst(close_values[start : i + 1])
        hurst_list.append(hurst_val)

        fee_income = pool.estimate_fee_income(vol, pool_fee_tier=POOL_FEE_TIER, tvl_estimado_usd=tvl_usd)
        cash += fee_income

        out_of_range = not _price_in_range(price, pool.lower_price, pool.upper_price)
        beyond_buffer = _out_of_range_with_buffer(price, pool.lower_price, pool.upper_price, REBALANCE_BUFFER)
        cooldown_ok = (i - last_rebalance_hour) >= COOLDOWN_HOURS
        if out_of_range and beyond_buffer and hurst_val > HURST_THRESHOLD and cooldown_ok:
            pool_value_out = pool.calculate_current_value(price)
            cash += pool_value_out - GAS_COST_REBALANCE
            num_rebalances += 1
            last_rebalance_hour = i
            lower_price = price * (1 - RANGE_PCT)
            upper_price = price * (1 + RANGE_PCT)
            pool = UniswapPosition(price, lower_price, upper_price, INITIAL_CAPITAL)
            cash -= INITIAL_CAPITAL

        lp_list.append(pool.calculate_current_value(price) + cash)

    series_lp = pd.Series(lp_list, index=df.index)
    series_hurst = pd.Series(hurst_list, index=df.index)
    # Hold wstETH: valor em USD = capital_inicial * (preço_wstETH_t / preço_wstETH_0)
    wsteth_0 = wsteth_usd.iloc[0]
    if wsteth_0 <= 0:
        wsteth_0 = 1.0
    series_hold = INITIAL_CAPITAL * (wsteth_usd / wsteth_0)
    series_hold.index = df.index
    return series_lp, series_hold, num_rebalances, series_hurst


def main() -> None:
    if not CSV_RATIO_PATH.exists():
        raise FileNotFoundError(
            f"CSV não encontrado: {CSV_RATIO_PATH}. Execute data_loader_lst.py primeiro."
        )
    df = pd.read_csv(CSV_RATIO_PATH)
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.sort_values("Date").reset_index(drop=True)

    df_llama = _load_defi_llama_lst()
    if df_llama is not None:
        print("Usando dados DeFi Llama (wstETH/WETH pool) para fees.")
    else:
        print("defi_llama_lst_pool_data.csv não encontrado; usando TVL fixo.")

    series_lp, series_hold, num_rebalances, series_hurst = run_backtest(df, df_llama=df_llama)

    lp_start = series_lp.iloc[0]
    lp_end = series_lp.iloc[-1]
    hold_start = series_hold.iloc[0]
    hold_end = series_hold.iloc[-1]
    ret_lp_pct = (lp_end - lp_start) / lp_start * 100
    ret_hold_pct = (hold_end - hold_start) / hold_start * 100
    hurst_mean = float(series_hurst.mean())

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), sharex=True, height_ratios=[1.2, 0.8])
    dates = df["Date"]

    ax1.plot(dates, series_lp.values, color="green", linewidth=0.9, alpha=0.9, label="LP wstETH/ETH")
    ax1.plot(dates, series_hold.values, color="orange", linewidth=0.8, alpha=0.9, label="Hold wstETH")
    ax1.set_ylabel("Valor (USD)")
    ax1.set_title("Pares Correlacionados: LP wstETH/WETH vs Hold wstETH | Range 0.5%")
    ax1.legend(loc="upper left")
    ax1.grid(True, alpha=0.3)

    ax2.plot(dates, series_hurst.values, color="green", linewidth=0.6, alpha=0.9, label="Hurst")
    ax2.axhline(y=HURST_THRESHOLD, color="red", linestyle="--", linewidth=1, label=f"Gatilho ({HURST_THRESHOLD})")
    ax2.set_xlabel("Data")
    ax2.set_ylabel("Hurst")
    ax2.set_ylim(0, 1)
    ax2.legend(loc="upper right")
    ax2.grid(True, alpha=0.3)

    fig.tight_layout()
    out_path = DEFI_DIR / "backtest_lst.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Gráfico salvo: {out_path}")

    print("\n" + "=" * 60)
    print("  RESULTADOS BACKTEST wstETH/WETH (Pares Correlacionados)")
    print("=" * 60)
    print(f"  Retorno Total - LP wstETH/ETH:   {ret_lp_pct:+.2f}%")
    print(f"  Retorno Total - Hold wstETH:    {ret_hold_pct:+.2f}%")
    print(f"  Rebalanceamentos:              {num_rebalances}")
    print(f"  Média do Hurst:                 {hurst_mean:.4f}")
    print("=" * 60)
    print(f"  LP:    ${lp_start:,.2f}  ->  ${lp_end:,.2f}")
    print(f"  Hold:  ${hold_start:,.2f}  ->  ${hold_end:,.2f}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
