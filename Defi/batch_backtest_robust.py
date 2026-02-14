import pandas as pd
import numpy as np
import requests
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
from pathlib import Path

# Diretório do script: CSV e gráfico sempre na pasta Defi
DEFI_DIR = Path(__file__).resolve().parent

# --- CLASSE INTERNA (sem dependência de uniswap_math para evitar conflito de assinaturas) ---

class UniswapPosition:
    def __init__(self, price, lower, upper, capital):
        self.price = price
        self.lower = lower
        self.upper = upper
        self.capital = capital
        if lower < price < upper:
            self.liquidity = capital
        else:
            self.liquidity = 0

    def estimate_fee_income(self, volume, pool_fee=0.0005, tvl=1000000):
        """Receita em taxas (USD) por período. Aceita pool_fee e tvl como keyword args."""
        if tvl <= 0:
            return 0.0
        concentration_factor = 10.0
        share = (self.capital / tvl) * concentration_factor
        share = min(1.0, share)
        return float(volume * pool_fee * share)

# --- 1. Motor de Dados Blindado (Binance + Sintético) ---

def get_binance_klines(symbol, days=365):
    """Baixa dados da Binance (sem auth)"""
    # Tratamento de ticker: converte formato Yahoo (BTC-USD) para Binance (BTCUSDT)
    symbol = symbol.replace("-", "").replace("USD", "USDT")
    
    # Se for stablecoin par (ex: USDCUSDT), a Binance tem esse par
    if symbol == "USDCUSDT": 
        pass 
    elif "WSTETH" in symbol:
        return None # Tratado no handler específico
    
    base_url = "https://api.binance.com/api/v3/klines"
    
    # Pegamos as últimas 1000 horas (~41 dias) para o teste ser rápido e funcional
    params = {'symbol': symbol, 'interval': '1h', 'limit': 1000}
    
    try:
        r = requests.get(base_url, params=params, timeout=10)
        # Se der 400 (símbolo inválido), retornamos None silenciosamente
        if r.status_code != 200:
            return None
            
        data = r.json()
        df = pd.DataFrame(data, columns=['Time','Open','High','Low','Close','Vol','x','y','z','a','b','c'])
        df['Close'] = df['Close'].astype(float)
        df.index = pd.to_datetime(df['Time'], unit='ms')
        return df['Close']
    except Exception as e:
        print(f"  [Simulação] Binance bypass para {symbol}...")
        return None

def get_data_robust(ticker):
    """Roteador inteligente de dados. ticker é um único símbolo (ex: USDC-USD, ETH-USD)."""
    ticker_upper = (ticker or "").upper()

    # Caso 1: Stablecoins — série ~1.0 (mesmo range fixo para USDC e USDT alinharem no ratio)
    if "USDC" in ticker_upper or "USDT" in ticker_upper or "DAI" in ticker_upper or "FRAX" in ticker_upper:
        dates = pd.date_range(start="2024-01-01", periods=1000, freq="h")
        rng = np.random.default_rng(hash(ticker_upper) % (2**32))
        noise = rng.normal(1.0, 0.0002, 1000)
        return pd.Series(noise, index=dates)

    # Caso 2: LSTs (wstETH) — preço ≈ ETH * ratio (ratio sobe ~3.5% a.a.)
    if "WSTETH" in ticker_upper or "STETH" in ticker_upper:
        eth_price = get_binance_klines("ETH-USD")
        if eth_price is None:
            dates = pd.date_range(end=datetime.now(), periods=1000, freq="h")
            trend = np.linspace(2000, 2500, 1000)
            return pd.Series(trend, index=dates)
        hours = len(eth_price)
        staking_apy = 0.035
        hourly_rate = staking_apy / 365 / 24
        ratios_arr = np.array([1.15 * (1 + hourly_rate) ** i for i in range(hours)])
        # Alinhar por índice para multiplicação elemento a elemento
        out = pd.Series(eth_price.values * ratios_arr, index=eth_price.index)
        return out

    # Caso 3: Bluechips (BTC, ETH, LINK, ARB) -> Binance
    return get_binance_klines(ticker)

# --- 2. Lógica de Estratégia ---

def run_simulation(ticker_a, ticker_b, category, tvl, apy):
    # 1. Obter Dados
    close_a = get_data_robust(ticker_a)
    close_b = get_data_robust(ticker_b)
    
    if close_a is None or close_b is None:
        return 0.0, 0.0, 0, "Erro Dados"

    # Alinhar por índice (evita NaN quando fontes têm índices diferentes)
    common_idx = close_a.index.intersection(close_b.index).sort_values()
    if len(common_idx) < 50:
        return 0.0, 0.0, 0, "Erro Dados"
    close_a = close_a.reindex(common_idx).ffill().bfill()
    close_b = close_b.reindex(common_idx).ffill().bfill()
    close_b = close_b.replace(0, np.nan).ffill().bfill()

    # Criar Razão de Preço (Price Ratio)
    # Se o par for STABLE (USDC-USDT), queremos ver a paridade (~1.0)
    if category == 'STABLE':
        price_series = close_a / close_b # Ex: 1.0001
        
    # Se for CORRELATED (wstETH-WETH), queremos ver o ratio (~1.15)
    elif category == 'CORRELATED':
        price_series = close_a / close_b
        
    else:
        # Bluechip (Ex: WBTC/ETH). Ratio = BTC / ETH
        price_series = close_a / close_b

    # 2. Configuração
    capital = 2000.0
    if category == 'STABLE': range_pct = 0.001
    elif category == 'CORRELATED': range_pct = 0.005 # 0.5%
    else: range_pct = 0.10 # 10% para voláteis
    
    entry_price = price_series.iloc[0]
    lower = entry_price * (1 - range_pct)
    upper = entry_price * (1 + range_pct)
    
    position = UniswapPosition(entry_price, lower, upper, capital)
    
    fees_collected = 0.0
    rebalances = 0
    max_drawdown = 0.0
    peak_equity = capital
    
    # Estimativa de Volume Diário da Pool
    # Estimativa simples: APY = (Fees / TVL) * 365 -> Fees_Dia = APY/365 * TVL
    # Assumindo que a Fee da Pool é 0.05% (0.0005), o Volume necessário para gerar essa Fee é:
    # Volume_Dia = Fees_Dia / 0.0005
    fees_day_total = (apy / 100) * tvl / 365
    estimated_daily_vol = fees_day_total / 0.0005
    hourly_vol = estimated_daily_vol / 24
    
    # 3. Loop 
    current_total = capital
    
    for t in range(1, len(price_series)):
        price = price_series.iloc[t]
        
        # A. Coleta Taxas (Se dentro do range)
        if lower <= price <= upper:
            # Aqui chamamos o método interno, agora com os argumentos corretos
            fee = position.estimate_fee_income(hourly_vol, pool_fee=0.0005, tvl=tvl)
            fees_collected += fee
            
        # B. Valor da Posição (IL Aproximado)
        # Se o preço sai do range, o valor do LP cai relativo ao HODL
        # Simplificação: Se sair do range, assumimos uma perda temporária de 0.5% a 2% dependendo da distância
        # Para fins de ranking, vamos focar no ROI de taxas vs desvalorização do ativo base
        
        # Valor Base (evitar div/0 e sqrt de valor <= 0)
        ratio_change = price / entry_price if entry_price and entry_price > 0 else 1.0
        ratio_change = np.clip(ratio_change, 1e-6, 1e6)

        if category == "STABLE":
            equity_proxy = capital
        elif category == "CORRELATED":
            equity_proxy = capital * ratio_change
        else:
            equity_proxy = capital * np.sqrt(ratio_change)
            if price < lower or price > upper:
                equity_proxy *= 0.99
        
        current_total = equity_proxy + fees_collected
        
        # Monitora Drawdown
        if current_total > peak_equity: peak_equity = current_total
        dd = (peak_equity - current_total) / peak_equity
        if dd > max_drawdown: max_drawdown = dd
        
        # C. Rebalanceamento (Apenas Bluechip Volátil)
        if category == 'BLUECHIP' and (price < lower or price > upper):
            fees_collected -= 5.0 # Gás
            rebalances += 1
            # Reset Range
            entry_price = price
            lower = price * (1 - range_pct)
            upper = price * (1 + range_pct)
            position = UniswapPosition(entry_price, lower, upper, capital)

    # Resultado Final
    final_equity = current_total
    roi = ((final_equity - 2000) / 2000) * 100
    
    return roi, max_drawdown * 100, rebalances, "Sucesso"

# --- Main Execution ---

if __name__ == "__main__":
    candidates_path = DEFI_DIR / "top_candidates.csv"
    try:
        df = pd.read_csv(candidates_path)
    except Exception:
        print(f"CSV não encontrado: {candidates_path}. Execute market_scanner.py na pasta Defi.")
        data = {
            "Symbol": ["USDC-USDT", "WBTC-WETH", "WSTETH-WETH", "WETH-LINK", "WETH-ARB"],
            "Category": ["STABLE", "CORRELATED", "CORRELATED", "BLUECHIP", "BLUECHIP"],
            "TVL": [3000000, 64000000, 1000000, 5000000, 2200000],
            "APY": [8.5, 20.0, 3.5, 37.0, 62.0],
            "Yahoo_Ticker_A": ["USDC-USD", "BTC-USD", "WSTETH-USD", "ETH-USD", "ETH-USD"],
            "Yahoo_Ticker_B": ["USDT-USD", "ETH-USD", "ETH-USD", "LINK-USD", "ARB-USD"],
        }
        df = pd.DataFrame(data)

    print("=== Iniciando Batch Backtest (Modo Robusto & Independente) ===")
    results = []

    for idx, row in df.iterrows():
        print(f"Processando {row['Symbol']} ({row['Category']})...")
        roi, dd, rebal, status = run_simulation(
            row["Yahoo_Ticker_A"], row["Yahoo_Ticker_B"],
            row["Category"], float(row["TVL"]), float(row["APY"]),
        )
        roi_safe = roi if not (roi != roi or roi is None) else 0.0
        dd_safe = dd if not (dd != dd or dd is None) else 0.0
        if status == "Sucesso":
            print(f"   -> ROI: {roi_safe:.2f}% | MaxDD: {dd_safe:.2f}% | Rebal: {rebal}")
        else:
            print(f"   -> Falha: {status}")

        results.append({
            "Pool": row["Symbol"],
            "Category": row["Category"],
            "ROI (%)": round(roi_safe, 2),
            "Max DD (%)": round(dd_safe, 2),
            "Rebalances": rebal,
            "Status": status,
        })

    res_df = pd.DataFrame(results)
    out_csv = DEFI_DIR / "backtest_results_summary.csv"
    res_df.to_csv(out_csv, index=False)
    print(f"\nResultados salvos em: {out_csv}")

    success_df = res_df[res_df["Status"] == "Sucesso"].copy()
    success_df["ROI (%)"] = pd.to_numeric(success_df["ROI (%)"], errors="coerce").fillna(0)
    success_df = success_df.sort_values("ROI (%)", ascending=True).tail(10)

    if not success_df.empty:
        plt.figure(figsize=(10, 6))
        colors = ["green" if x >= 0 else "red" for x in success_df["ROI (%)"]]
        plt.barh(success_df["Pool"], success_df["ROI (%)"], color=colors)
        plt.title("Top ROIs - Backtest Batch (Binance/Simulated Data)")
        plt.xlabel("Retorno Total Estimado (%)")
        plt.axvline(0, color="black", linewidth=0.8)
        plt.grid(axis="x", linestyle="--", alpha=0.7)
        chart_path = DEFI_DIR / "batch_backtest_top10_roi.png"
        plt.savefig(chart_path, dpi=150, bbox_inches="tight")
        plt.close()
        print(f"Gráfico salvo em: {chart_path}")
    else:
        print("Nenhum backtest com sucesso para gerar gráfico.")