"""
Exemplo de Uso - Quant Factory Fase 1

Demonstra o uso do DataLoader e dos filtros de física para análise de regime de mercado.

PRÉ-REQUISITO: Instale o pacote em modo desenvolvimento antes de executar:
    pip install -e .
"""

import sys
import os
from pathlib import Path

# Configura encoding UTF-8 para Windows
if sys.platform == 'win32':
    os.environ['PYTHONIOENCODING'] = 'utf-8'
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8')

# Adiciona diretório pai ao path se necessário
current_dir = Path.cwd()
if current_dir.name == "CryptoQuant":
    parent_dir = current_dir.parent
    parent_str = str(parent_dir)
    if parent_str not in sys.path:
        sys.path.insert(0, parent_str)
else:
    # Se não está em CryptoQuant, adiciona o diretório atual
    current_str = str(current_dir)
    if current_str not in sys.path:
        sys.path.insert(0, current_str)

# Verifica se o pacote está instalado
try:
    from CryptoQuant.data_engine import DataLoader
    from CryptoQuant.physics_lab import (
        calculate_shannon_entropy,
        detect_low_entropy_regime,
        calculate_hurst_exponent,
        calculate_rolling_hurst,
        classify_market_regime,
        is_strategy_compatible
    )
except ImportError as e:
    print("=" * 60)
    print("ERRO DE IMPORTACAO")
    print("=" * 60)
    
    # Detecta se está executando de dentro de CryptoQuant
    from pathlib import Path
    current_dir = Path.cwd()
    
    if current_dir.name == "CryptoQuant":
        print("\nAVISO: Voce esta executando de dentro do diretorio CryptoQuant.")
        print("\nSOLUÇÃO: Execute do diretório PAI (CryptoCrazy):")
        print("  cd ..")
        print("  python CryptoQuant/example_usage.py")
        print("\nOU instale/reinstale o pacote:")
        print("  pip install -e . --force-reinstall")
    else:
        print("\nO pacote CryptoQuant não está instalado.")
        print("\nPara corrigir, execute:")
        print("  1. cd CryptoQuant")
        print("  2. pip install -e .")
    
    print("\nDetalhes do erro:")
    print(f"  {e}")
    print("=" * 60)
    sys.exit(1)

import numpy as np
import polars as pl


def example_dataloader():
    """Exemplo de uso do DataLoader com Polars LazyFrames."""
    print("=" * 60)
    print("EXEMPLO 1: DataLoader com Avaliação Preguiçosa")
    print("=" * 60)
    
    # Simula dados de tick (exemplo)
    # Em produção, você carregaria de arquivo CSV/Parquet real
    # Cria range de timestamps de hora em hora usando Python datetime
    from datetime import datetime, timedelta
    start_date = datetime(2023, 1, 1)
    end_date = datetime(2023, 12, 31, 23, 0, 0)
    dates_list = []
    current = start_date
    while current <= end_date:
        dates_list.append(current)
        current += timedelta(hours=1)
    
    # Gera dados sintéticos
    np.random.seed(42)
    n_points = len(dates_list)
    prices = 100 + np.cumsum(np.random.randn(n_points) * 0.5)
    
    df = pl.DataFrame({
        "timestamp": dates_list,
        "open": prices,
        "high": prices * 1.01,
        "low": prices * 0.99,
        "close": prices,
        "volume": np.random.randint(1000, 10000, n_points)
    })
    
    # Cria DataLoader (lazy=True por padrão)
    loader = DataLoader(data=df.lazy(), lazy=True)
    print(f"DataLoader criado: {loader}")
    print(f"Schema: {loader.get_lazy().collect_schema()}")
    
    # Reamostra para M5 (5 minutos) - resolve "Ilusão Intra-bar"
    print("\nReamostrando dados para intervalo M5...")
    m5_data = loader.resample(
        time_column="timestamp",
        interval="5m",
        agg_dict={
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum"
        }
    )
    
    # Materializa (executa o plano otimizado)
    m5_df = m5_data.collect()
    print(f"Dados reamostrados: {len(m5_df)} barras M5")
    print(f"\nPrimeiras 5 linhas:")
    try:
        print(m5_df.head(5))
    except UnicodeEncodeError:
        # Fallback para Windows com encoding limitado
        print(f"Shape: {m5_df.shape}")
        print(f"Colunas: {m5_df.columns}")
        print(f"Primeira linha timestamp: {m5_df['timestamp'][0]}")
    
    # Converte para NumPy (compatível com VectorBT)
    numpy_data = m5_data.to_numpy(columns=["open", "high", "low", "close"])
    print(f"\nArray NumPy shape: {numpy_data.shape}")
    print(f"Pronto para VectorBT backtesting!")


def example_entropy():
    """Exemplo de cálculo de Entropia de Shannon."""
    print("\n" + "=" * 60)
    print("EXEMPLO 2: Entropia de Shannon - Detecção de Regime")
    print("=" * 60)
    
    # Gera série de preços sintética com diferentes regimes
    np.random.seed(42)
    n = 1000
    
    # Regime 1: Alta volatilidade (alta entropia)
    regime1 = 100 + np.cumsum(np.random.randn(n // 2) * 2.0)
    
    # Regime 2: Tendência forte (baixa entropia - herding)
    trend = np.linspace(regime1[-1], regime1[-1] + 20, n // 2)
    noise = np.random.randn(n // 2) * 0.1
    regime2 = trend + noise
    
    prices = np.concatenate([regime1, regime2])
    
    # Calcula entropia rolante
    print("Calculando Entropia de Shannon (janela=252)...")
    entropy = calculate_shannon_entropy(
        returns=prices,
        window=252,
        bins=50,
        normalize=True
    )
    
    # Detecta regimes de baixa entropia
    low_entropy = detect_low_entropy_regime(entropy, threshold=0.3, window=5)
    
    print(f"\nEstatísticas de Entropia:")
    print(f"  Média: {np.nanmean(entropy):.3f}")
    print(f"  Mínima: {np.nanmin(entropy):.3f}")
    print(f"  Máxima: {np.nanmax(entropy):.3f}")
    print(f"\nPeríodos de Baixa Entropia (Herding): {np.sum(low_entropy)} de {len(low_entropy)}")
    
    if np.any(low_entropy):
        print("ATENCAO: Detectado regime de baixa entropia!")
        print("   → Ativar 'Circuit Breaker': não abrir novas posições")
        print("   → Apertar stop losses para proteger capital")


def example_hurst():
    """Exemplo de cálculo do Expoente de Hurst."""
    print("\n" + "=" * 60)
    print("EXEMPLO 3: Expoente de Hurst - Classificação de Regime")
    print("=" * 60)
    
    np.random.seed(42)
    
    # Teste 1: Passeio Aleatório (H ≈ 0.5)
    print("\n1. Testando Passeio Aleatório...")
    random_walk = np.cumsum(np.random.randn(500))
    H_random = calculate_hurst_exponent(random_walk, method="R/S")
    regime_random = classify_market_regime(H_random)
    print(f"   Hurst = {H_random:.3f} → Regime: {regime_random}")
    
    # Teste 2: Tendência Persistente (H > 0.5)
    print("\n2. Testando Tendência Persistente...")
    trend = np.linspace(0, 100, 500) + np.random.randn(500) * 0.5
    H_trend = calculate_hurst_exponent(trend, method="R/S")
    regime_trend = classify_market_regime(H_trend)
    print(f"   Hurst = {H_trend:.3f} → Regime: {regime_trend}")
    
    # Teste 3: Reversão à Média (H < 0.5)
    print("\n3. Testando Reversão à Média...")
    mean_reverting = np.sin(np.linspace(0, 10 * np.pi, 500)) + np.random.randn(500) * 0.1
    H_revert = calculate_hurst_exponent(mean_reverting, method="R/S")
    regime_revert = classify_market_regime(H_revert)
    print(f"   Hurst = {H_revert:.3f} → Regime: {regime_revert}")
    
    # Verifica compatibilidade de estratégias
    print("\n4. Verificando Compatibilidade de Estratégias:")
    
    # Estratégia de tendência em mercado de tendência
    compatible1 = is_strategy_compatible("trend_following", H_trend)
    print(f"   Trend Following em mercado trending: {compatible1} ✓" if compatible1 else f"   Trend Following em mercado trending: {compatible1} ✗")
    
    # Estratégia de tendência em mercado de reversão
    compatible2 = is_strategy_compatible("trend_following", H_revert)
    print(f"   Trend Following em mercado mean-reverting: {compatible2} ✗" if not compatible2 else f"   Trend Following em mercado mean-reverting: {compatible2} ✓")
    
    # Estratégia de reversão em mercado de reversão
    compatible3 = is_strategy_compatible("mean_reversion", H_revert)
    print(f"   Mean Reversion em mercado mean-reverting: {compatible3} ✓" if compatible3 else f"   Mean Reversion em mercado mean-reverting: {compatible3} ✗")


def example_integration():
    """Exemplo de integração completa: DataLoader + Física."""
    print("\n" + "=" * 60)
    print("EXEMPLO 4: Integração Completa")
    print("=" * 60)
    
    # Simula pipeline completo
    print("\nSimulando pipeline de análise de regime:")
    print("  1. Carregar dados (DataLoader)")
    print("  2. Reamostrar para timeframe de análise")
    print("  3. Calcular filtros de física (Entropia + Hurst)")
    print("  4. Classificar regime e decidir estratégia")
    
    # Em produção, você faria:
    # loader = DataLoader.from_csv("data/prices.csv")
    # df = loader.resample("timestamp", "1h").collect()
    # entropy = calculate_shannon_entropy(df["close"])
    # hurst = calculate_rolling_hurst(df["close"], window=252)
    # ...
    
    print("\n[OK] Pipeline implementado e pronto para Fase 2 (Motor Genetico)!")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("QUANT FACTORY - FASE 1: EXEMPLOS DE USO")
    print("=" * 60)
    
    try:
        example_dataloader()
        example_entropy()
        example_hurst()
        example_integration()
        
        print("\n" + "=" * 60)
        print("[OK] TODOS OS EXEMPLOS EXECUTADOS COM SUCESSO!")
        print("=" * 60)
        
    except Exception as e:
        print(f"\n[ERRO] Erro durante execucao: {e}")
        import traceback
        traceback.print_exc()
