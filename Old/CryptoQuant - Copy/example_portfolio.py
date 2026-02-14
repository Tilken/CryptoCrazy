"""
Exemplo de Uso - Quant Factory Fase 4: Otimização de Portfólio

Demonstra o uso completo de HRP + RMT para otimização de portfólio de estratégias.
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
    current_str = str(current_dir)
    if current_str not in sys.path:
        sys.path.insert(0, current_str)

# Verifica se o pacote está instalado
try:
    from CryptoQuant.portfolio import (
        optimize_strategies_portfolio,
        clean_correlation_matrix_rmt,
        marchenko_pastur_distribution
    )
except ImportError as e:
    print("=" * 60)
    print("[ERRO] ERRO DE IMPORTACAO")
    print("=" * 60)
    print(f"\nDetalhes: {e}")
    print("\nExecute: pip install -e .")
    sys.exit(1)

import numpy as np
from datetime import datetime, timedelta
import random


def generate_strategy_returns(n_strategies: int = 5, n_periods: int = 252) -> list:
    """
    Gera retornos sintéticos de múltiplas estratégias com correlações variadas.
    """
    np.random.seed(42)
    
    # Gera matriz de correlação (algumas estratégias correlacionadas)
    base_corr = 0.3
    correlation_matrix = np.eye(n_strategies) * (1 - base_corr) + base_corr
    
    # Adiciona alguns clusters de correlação alta
    if n_strategies >= 3:
        correlation_matrix[0, 1] = 0.7
        correlation_matrix[1, 0] = 0.7
    if n_strategies >= 5:
        correlation_matrix[2, 3] = 0.6
        correlation_matrix[3, 2] = 0.6
    
    # Gera retornos correlacionados
    mean_returns = np.random.uniform(0.0005, 0.002, n_strategies)  # 0.05% a 0.2% por dia
    std_returns = np.random.uniform(0.01, 0.03, n_strategies)  # 1% a 3% volatilidade diária
    
    # Decomposição de Cholesky para gerar retornos correlacionados
    try:
        cov_matrix = np.outer(std_returns, std_returns) * correlation_matrix
        L = np.linalg.cholesky(cov_matrix)
        random_shocks = np.random.randn(n_periods, n_strategies)
        returns = (mean_returns + (L @ random_shocks.T)).T
    except:
        # Fallback: retornos independentes
        returns = np.random.normal(mean_returns, std_returns, (n_periods, n_strategies))
    
    # Converte para lista de arrays
    strategy_returns = [returns[:, i] for i in range(n_strategies)]
    
    return strategy_returns


def example_portfolio_optimization():
    """Exemplo de otimização de portfólio com HRP + RMT."""
    print("=" * 60)
    print("FASE 4: OTIMIZACAO DE PORTFOLIO (HRP + RMT)")
    print("=" * 60)
    
    # 1. Gera retornos de estratégias
    print("\n1. Gerando retornos de estrategias sinteticas...")
    n_strategies = 5
    n_periods = 252  # 1 ano de dados diários
    strategy_returns = generate_strategy_returns(n_strategies, n_periods)
    strategy_names = [f"Estrategia_{i+1}" for i in range(n_strategies)]
    
    print(f"   [OK] {n_strategies} estrategias geradas com {n_periods} periodos cada")
    print(f"   Retorno medio por estrategia:")
    for i, (name, ret) in enumerate(zip(strategy_names, strategy_returns)):
        mean_ret = np.mean(ret) * 252  # Anualizado
        std_ret = np.std(ret) * np.sqrt(252)  # Anualizado
        sharpe = mean_ret / std_ret if std_ret > 0 else 0
        print(f"     {name}: {mean_ret*100:.2f}% retorno, {std_ret*100:.2f}% vol, Sharpe={sharpe:.2f}")
    
    # 2. Otimização sem RMT (baseline)
    print("\n2. Otimizacao HRP sem RMT (baseline)...")
    result_no_rmt = optimize_strategies_portfolio(
        strategy_returns=strategy_returns,
        strategy_names=strategy_names,
        use_rmt=False,
        min_weight=0.0,
        max_weight=1.0
    )
    
    print(f"   [OK] Portfólio otimizado")
    print(f"   Pesos:")
    for name, alloc in result_no_rmt['strategy_allocations'].items():
        print(f"     {name}: {alloc['weight']*100:.2f}% (risco: {alloc['risk_contribution_pct']:.2f}%)")
    print(f"   Retorno esperado: {result_no_rmt['stats']['portfolio_return']*252*100:.2f}% (anualizado)")
    print(f"   Volatilidade: {result_no_rmt['stats']['portfolio_std']*np.sqrt(252)*100:.2f}% (anualizada)")
    print(f"   Sharpe Ratio: {result_no_rmt['stats']['sharpe_ratio']*np.sqrt(252):.2f} (anualizado)")
    
    # 3. Otimização com RMT
    print("\n3. Otimizacao HRP com RMT (limpeza de ruido)...")
    result_rmt = optimize_strategies_portfolio(
        strategy_returns=strategy_returns,
        strategy_names=strategy_names,
        use_rmt=True,
        rmt_confidence=0.95,
        min_weight=0.0,
        max_weight=1.0
    )
    
    print(f"   [OK] Portfólio otimizado com RMT")
    print(f"   Pesos:")
    for name, alloc in result_rmt['strategy_allocations'].items():
        print(f"     {name}: {alloc['weight']*100:.2f}% (risco: {alloc['risk_contribution_pct']:.2f}%)")
    print(f"   Retorno esperado: {result_rmt['stats']['portfolio_return']*252*100:.2f}% (anualizado)")
    print(f"   Volatilidade: {result_rmt['stats']['portfolio_std']*np.sqrt(252)*100:.2f}% (anualizada)")
    print(f"   Sharpe Ratio: {result_rmt['stats']['sharpe_ratio']*np.sqrt(252):.2f} (anualizado)")
    
    # 4. Estatísticas RMT
    if result_rmt['stats'].get('rmt_stats'):
        rmt_stats = result_rmt['stats']['rmt_stats']
        print(f"\n   [RMT] Estatisticas de limpeza:")
        print(f"     Autovalores significativos: {rmt_stats.get('significant_eigenvalues', 'N/A')}/{rmt_stats.get('total_eigenvalues', 'N/A')}")
        print(f"     Lambda max teorico: {rmt_stats.get('lambda_max_theoretical', 0):.4f}")
        print(f"     Lambda max observado: {rmt_stats.get('max_eigenvalue', 0):.4f}")
    
    # 5. Comparação
    print("\n4. Comparacao:")
    print(f"   Sem RMT: Sharpe = {result_no_rmt['stats']['sharpe_ratio']*np.sqrt(252):.2f}")
    print(f"   Com RMT: Sharpe = {result_rmt['stats']['sharpe_ratio']*np.sqrt(252):.2f}")
    
    improvement = ((result_rmt['stats']['sharpe_ratio'] - result_no_rmt['stats']['sharpe_ratio']) / 
                   abs(result_no_rmt['stats']['sharpe_ratio']) * 100) if result_no_rmt['stats']['sharpe_ratio'] != 0 else 0
    print(f"   Melhoria: {improvement:+.2f}%")
    
    print("\n" + "=" * 60)
    print("[OK] OTIMIZACAO CONCLUIDA!")
    print("=" * 60)


def example_rmt_only():
    """Exemplo de uso isolado de RMT."""
    print("\n" + "=" * 60)
    print("EXEMPLO: Random Matrix Theory (RMT)")
    print("=" * 60)
    
    # Gera retornos com ruído
    np.random.seed(42)
    n_assets = 10
    n_periods = 100
    
    # Retornos com correlação alta (ruído)
    returns = np.random.randn(n_assets, n_periods) * 0.02
    
    print(f"\nMatriz de correlacao original:")
    original_corr = np.corrcoef(returns)
    print(f"  Media das correlacoes: {np.mean(original_corr[np.triu_indices(n_assets, k=1)]):.4f}")
    print(f"  Desvio padrao: {np.std(original_corr[np.triu_indices(n_assets, k=1)]):.4f}")
    
    # Limpa com RMT
    cleaned_corr, _, stats = clean_correlation_matrix_rmt(returns, confidence=0.95)
    
    print(f"\nMatriz de correlacao limpa (RMT):")
    print(f"  Media das correlacoes: {np.mean(cleaned_corr[np.triu_indices(n_assets, k=1)]):.4f}")
    print(f"  Desvio padrao: {np.std(cleaned_corr[np.triu_indices(n_assets, k=1)]):.4f}")
    
    print(f"\nEstatisticas RMT:")
    print(f"  Autovalores significativos: {stats['significant_eigenvalues']}/{stats['total_eigenvalues']}")
    print(f"  Lambda max teorico (Marchenko-Pastur): {stats['lambda_max_theoretical']:.4f}")
    print(f"  Lambda max observado: {stats['max_eigenvalue']:.4f}")
    
    if stats['max_eigenvalue'] > stats['lambda_max_theoretical']:
        print(f"  [OK] Autovalor maximo esta acima do ruido teorico (correlacao real detectada)")
    else:
        print(f"  [AVISO] Autovalor maximo dentro do ruido teorico (pode ser apenas ruido)")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("QUANT FACTORY - FASE 4: OTIMIZACAO DE PORTFOLIO")
    print("=" * 60)
    
    try:
        example_portfolio_optimization()
        example_rmt_only()
        
        print("\n" + "=" * 60)
        print("[OK] TODOS OS EXEMPLOS EXECUTADOS COM SUCESSO!")
        print("=" * 60)
        
    except Exception as e:
        print(f"\n[ERRO] Erro durante execucao: {e}")
        import traceback
        traceback.print_exc()
