"""
Script de Diagnóstico - Verifica se as estratégias base funcionam nos dados

Execute este script para diagnosticar problemas com a mineração.
"""

import sys
from pathlib import Path

# Adiciona diretório pai ao path
sys.path.insert(0, str(Path(__file__).parent.parent))

import numpy as np
from datetime import datetime

def main():
    print("\n" + "="*70)
    print("DIAGNOSTICO DE ESTRATEGIAS - CryptoQuant")
    print("="*70)
    
    # Busca dados
    print("\n[1] Buscando dados da Bybit...")
    
    try:
        from CryptoQuant.data_engine import BybitDataFetcher
        
        fetcher = BybitDataFetcher()
        data, prices, timestamps = fetcher.fetch_data_for_mining(
            symbol="ETHUSDT",
            interval="1h",
            days=180  # 6 meses
        )
        
        print(f"    Dados carregados: {len(prices)} candles")
        print(f"    Periodo: {timestamps[0]} a {timestamps[-1]}")
        print(f"    Preco inicial: ${prices[0]:.2f}")
        print(f"    Preco final: ${prices[-1]:.2f}")
        print(f"    Variacao: {((prices[-1]/prices[0])-1)*100:.2f}%")
        
    except Exception as e:
        print(f"    ERRO ao buscar dados: {e}")
        print("    Usando dados sinteticos...")
        
        np.random.seed(42)
        n = 2000
        prices = 100 + np.cumsum(np.random.randn(n) * 0.5)
        data = {
            'open': np.roll(prices, 1),
            'high': prices * 1.01,
            'low': prices * 0.99,
            'close': prices,
            'volume': np.random.randint(1000, 10000, n).astype(float)
        }
        timestamps = np.arange(n)
    
    # Avalia estratégias semente
    print("\n[2] Avaliando estrategias semente...")
    
    from CryptoQuant.deletados.seed_strategies import (
        get_all_seed_strategies,
        evaluate_seed_strategies,
        print_seed_strategy_report
    )
    
    print_seed_strategy_report(data, prices)
    
    # Avalia primitivas de trading
    print("\n[3] Avaliando primitivas de trading...")
    
    from CryptoQuant.simulation import VectorBTBacktester
    from CryptoQuant.genome.indicators import (
        sma, ema, rsi, macd_line, bollinger_upper, bollinger_lower
    )
    
    close = data['close']
    
    primitives_to_test = [
        ("SMA10 > SMA50", lambda d: sma(d['close'], 10) > sma(d['close'], 50)),
        ("SMA20 > SMA100", lambda d: sma(d['close'], 20) > sma(d['close'], 100)),
        ("EMA10 > EMA30", lambda d: ema(d['close'], 10) > ema(d['close'], 30)),
        ("RSI < 30", lambda d: rsi(d['close'], 14) < 30),
        ("RSI < 40", lambda d: rsi(d['close'], 14) < 40),
        ("MACD > 0", lambda d: macd_line(d['close'], 12, 26) > 0),
        ("Close < BB Lower", lambda d: d['close'] < bollinger_lower(d['close'], 20, 2.0)),
        ("Close > SMA20", lambda d: d['close'] > sma(d['close'], 20)),
        ("Close > SMA50", lambda d: d['close'] > sma(d['close'], 50)),
    ]
    
    print(f"\n{'Primitiva':<25} {'Sharpe':>10} {'Trades':>8} {'WinRate':>10} {'Return':>10}")
    print("-" * 70)
    
    for name, func in primitives_to_test:
        try:
            entries = func(data)
            entries = np.nan_to_num(entries, nan=False).astype(bool)
            
            if not np.any(entries):
                print(f"{name:<25} {'N/A':>10} {'0':>8} {'N/A':>10} {'N/A':>10}")
                continue
            
            exits = np.roll(entries, 1) & ~entries
            exits[0] = False
            
            backtester = VectorBTBacktester(prices, fees=0.001)
            portfolio = backtester.run_backtest(entries, exits)
            metrics = backtester.get_metrics()
            
            sharpe = metrics.get('sharpe_ratio', 0)
            trades = metrics.get('num_trades', 0)
            wr = metrics.get('win_rate', 0) * 100
            ret = metrics.get('total_return', 0) * 100
            
            print(f"{name:<25} {sharpe:>10.3f} {trades:>8} {wr:>9.1f}% {ret:>9.2f}%")
            
        except Exception as e:
            print(f"{name:<25} ERROR: {e}")
    
    # Verifica caracteristicas do mercado
    print("\n[4] Caracteristicas do mercado...")
    
    try:
        from CryptoQuant.physics_lab import (
            calculate_hurst_exponent,
            classify_market_regime
        )
        
        hurst = calculate_hurst_exponent(prices)
        regime = classify_market_regime(prices)
        
        print(f"    Hurst Exponent: {hurst:.3f}")
        print(f"    Regime: {regime}")
        
        if hurst < 0.4:
            print("    -> Mercado MEAN-REVERTING (favorece estrategias de reversao)")
        elif hurst > 0.6:
            print("    -> Mercado TRENDING (favorece estrategias de tendencia)")
        else:
            print("    -> Mercado RANDOM (dificil para qualquer estrategia)")
            
    except Exception as e:
        print(f"    Erro ao calcular Hurst: {e}")
    
    # Recomendacoes
    print("\n[5] Recomendacoes...")
    
    results = evaluate_seed_strategies(data, prices)
    positive = [r for r in results if r[1] > 0]
    
    if len(positive) == 0:
        print("    ALERTA: Nenhuma estrategia semente tem Sharpe positivo!")
        print("    Isso indica que o mercado esta dificil ou os dados sao ruins.")
        print("    Sugestoes:")
        print("      1. Tente com BTCUSDT (geralmente mais previsivel)")
        print("      2. Tente com dados de 4h ou 1d (menos ruido)")
        print("      3. Use um periodo mais longo (365+ dias)")
    elif len(positive) < 5:
        print(f"    Apenas {len(positive)} estrategias tem Sharpe positivo.")
        print("    Mercado dificil. Considere:")
        print("      1. Reduzir filtros de qualidade")
        print("      2. Usar timeframe maior")
    else:
        print(f"    {len(positive)} estrategias tem Sharpe positivo!")
        print("    Mercado favoravel. O algoritmo deve conseguir evoluir.")
        best = positive[0]
        print(f"    Melhor estrategia: {best[0].name} (Sharpe: {best[1]:.3f})")
    
    print("\n" + "="*70)
    print("FIM DO DIAGNOSTICO")
    print("="*70 + "\n")


if __name__ == "__main__":
    main()
