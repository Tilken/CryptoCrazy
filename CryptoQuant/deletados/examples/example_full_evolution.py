"""
Exemplo Completo - Evolução Genética com In-Sample/Out-of-Sample, Filtros e Monte Carlo

Demonstra o sistema completo de evolução genética com:
- Separação in-sample/out-of-sample
- Múltiplas gerações até conseguir portfólio bom
- Todos os filtros aplicados
- Simulação de Monte Carlo
"""

import sys
import os
from pathlib import Path

# Configura encoding UTF-8 para Windows
if sys.platform == 'win32':
    os.environ['PYTHONIOENCODING'] = 'utf-8'
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

# Adiciona diretório pai ao path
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

try:
    from CryptoQuant.evolution import GeneticEvolver, EvolutionConfig, FilterType
    from CryptoQuant.evolution.monte_carlo import MonteCarloSimulator
    import numpy as np
    from datetime import datetime, timedelta
except ImportError as e:
    print(f"[ERRO] Erro de importacao: {e}")
    print("Execute: pip install -e .")
    sys.exit(1)

import logging

# Configura logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)


def generate_sample_data_with_timestamps(n_points: int = 1000) -> tuple:
    """Gera dados sintéticos com timestamps."""
    np.random.seed(42)
    
    start_date = datetime(2023, 1, 1)
    timestamps = [start_date + timedelta(days=i) for i in range(n_points)]
    
    close = 100 + np.cumsum(np.random.randn(n_points) * 0.5)
    open_price = np.roll(close, 1)
    open_price[0] = 100
    high = np.maximum(open_price, close) * 1.01
    low = np.minimum(open_price, close) * 0.99
    volume = np.random.randint(1000, 10000, n_points)
    
    data = {
        'open': open_price,
        'high': high,
        'low': low,
        'close': close,
        'volume': volume.astype(float),
    }
    
    return data, close, np.array(timestamps)


def main():
    """Exemplo completo de evolução genética."""
    print("=" * 70)
    print("EVOLUCAO GENETICA COMPLETA - In-Sample/Out-of-Sample + Filtros + Monte Carlo")
    print("=" * 70)
    
    # 1. Gera dados
    print("\n1. Gerando dados sinteticos...")
    data, prices, timestamps = generate_sample_data_with_timestamps(n_points=1000)
    print(f"   [OK] {len(prices)} pontos gerados")
    print(f"   Periodo: {timestamps[0]} a {timestamps[-1]}")
    
    # 2. Configura evolução
    print("\n2. Configurando evolucao genetica...")
    config = EvolutionConfig(
        # População
        population_size=50,  # Para exemplo rápido (use 100-500 em produção)
        min_tree_height=2,
        max_tree_height=5,
        
        # Evolução
        n_generations=20,  # Para exemplo rápido (use 50-200+ em produção)
        crossover_prob=0.7,
        mutation_prob=0.3,
        tournament_size=3,
        elite_size=5,
        
        # Critérios de parada
        target_fitness=1.5,  # Sharpe alvo
        max_generations_without_improvement=5,
        
        # Separação de dados
        train_split=0.7,  # 70% treino, 30% teste
        use_out_of_sample=True,  # IMPORTANTE: Avalia em dados não vistos
        
        # Filtros
        use_filters=True,
        filter_config={
            'use_physics': True,
            'min_trades': 10,
            'min_trades_per_week': 1.0,  # Requisito do usuário
            'min_sharpe': 0.5
        },
        
        # Validação
        validate_best=True,
        validation_config={
            'num_tests': 50,  # Número de estratégias testadas (para DSR)
            'min_trades_per_week': 1.0,
            'min_sharpe': 0.5,
            'min_confidence': 0.95
        },
        
        # Monte Carlo
        use_monte_carlo=True,
        monte_carlo_simulations=50  # Para exemplo rápido (use 100+ em produção)
    )
    
    print(f"   [OK] Configuracao:")
    print(f"     Populacao: {config.population_size}")
    print(f"     Geracoes: {config.n_generations}")
    print(f"     Split treino/teste: {config.train_split*100:.0f}%/{100-config.train_split*100:.0f}%")
    print(f"     Out-of-sample: {'SIM' if config.use_out_of_sample else 'NAO'}")
    print(f"     Filtros: {'SIM' if config.use_filters else 'NAO'}")
    print(f"     Monte Carlo: {'SIM' if config.use_monte_carlo else 'NAO'}")
    
    # 3. Cria evolvedor
    print("\n3. Criando evolvedor genetico...")
    evolver = GeneticEvolver(config, logger=logging.getLogger())
    print(f"   [OK] Evolvedor criado")
    
    # 4. Executa evolução
    print("\n4. Executando evolucao genetica...")
    print("   " + "-" * 66)
    
    result = evolver.evolve(data, prices, timestamps)
    
    # 5. Mostra resultados
    print("\n5. Resultados da evolucao:")
    print("   " + "-" * 66)
    print(f"\n   Melhor estrategia encontrada:")
    print(f"     Fitness (treino): {result.best_train_fitness:.4f}")
    if result.best_test_fitness is not None:
        print(f"     Fitness (teste): {result.best_test_fitness:.4f}")
    else:
        print(f"     Fitness (teste): N/A")
    print(f"     Geracao final: {result.generation}")
    
    # Verifica se passou em out-of-sample
    if result.best_test_fitness:
        oos_ok = result.best_test_fitness > 0.5
        print(f"     Out-of-sample OK: {'SIM' if oos_ok else 'NAO'}")
        if not oos_ok:
            print(f"     [AVISO] Estrategia nao generaliza bem para dados nao vistos!")
    
    # 6. Mostra filtros
    if result.filter_results:
        print(f"\n   Resultados dos filtros:")
        all_passed = True
        for filter_result in result.filter_results:
            status = "PASSOU" if filter_result.passed else "FALHOU"
            print(f"     {filter_result.filter_type.value}: {status} - {filter_result.message}")
            if not filter_result.passed:
                all_passed = False
        
        if all_passed:
            print(f"     [OK] Todos os filtros passaram!")
        else:
            print(f"     [AVISO] Alguns filtros falharam")
    
    # 7. Mostra validação
    if result.validation_results:
        print(f"\n   Validacao completa (CPCV + DSR):")
        validation = result.validation_results
        print(f"     Passou: {'SIM' if validation['passed'] else 'NAO'}")
        
        if validation['cpcv_results']['num_splits'] > 0:
            cpcv = validation['cpcv_results']
            print(f"     CPCV: {cpcv['num_splits']} splits, Sharpe medio: {cpcv['mean_sharpe']:.4f}")
        
        if 'dsr_results' in validation:
            dsr = validation['dsr_results']
            print(f"     DSR: {dsr['dsr']:.4f}, Confianca: {dsr['confidence']*100:.2f}%")
    
    # 8. Mostra Monte Carlo
    if result.monte_carlo_results:
        print(f"\n   Simulacao de Monte Carlo:")
        mc = result.monte_carlo_results
        stats = mc['statistics']
        print(f"     Robustez: {'SIM' if mc['robust'] else 'NAO'}")
        print(f"     Taxa de passagem: {mc['pass_rate']*100:.2f}%")
        print(f"     Sharpe medio: {stats['mean_sharpe']:.4f}")
        print(f"     Sharpe percentil 5%: {stats['percentile_5_sharpe']:.4f}")
        print(f"     Sharpe percentil 95%: {stats['percentile_95_sharpe']:.4f}")
        print(f"     Drawdown maximo: {stats['max_drawdown']*100:.2f}%")
    
    # 9. Resumo final
    print("\n" + "=" * 70)
    print("RESUMO FINAL")
    print("=" * 70)
    
    print(f"\nFiltros aplicados:")
    print(f"  1. Physics (Hurst + Entropia)")
    print(f"  2. Minimo de trades: {config.filter_config.get('min_trades', 10)}")
    print(f"  3. Minimo de trades por semana: {config.filter_config.get('min_trades_per_week', 1.0)}")
    print(f"  4. Sharpe minimo: {config.filter_config.get('min_sharpe', 0.5)}")
    print(f"  5. Validacao completa (CPCV + DSR)")
    print(f"  6. Monte Carlo ({config.monte_carlo_simulations} simulacoes)")
    
    print(f"\nSeparacao de dados:")
    print(f"  In-Sample (Treino): {config.train_split*100:.0f}% dos dados")
    print(f"  Out-of-Sample (Teste): {100-config.train_split*100:.0f}% dos dados")
    print(f"  [OK] Estrategia avaliada em dados nao vistos durante evolucao")
    
    print(f"\nEvolucao:")
    print(f"  Geracoes executadas: {result.generation}")
    print(f"  Fitness treino: {result.best_train_fitness:.4f}")
    if result.best_test_fitness is not None:
        print(f"  Fitness teste: {result.best_test_fitness:.4f}")
    else:
        print(f"  Fitness teste: N/A")
    
    # Recomendação
    print(f"\nRecomendacao:")
    if result.best_test_fitness and result.best_test_fitness > 0.5:
        if result.validation_results and result.validation_results['passed']:
            if result.monte_carlo_results and result.monte_carlo_results['robust']:
                print(f"  [APROVADA] Estrategia pronta para producao!")
                print(f"    - Passou em out-of-sample")
                print(f"    - Passou em validacao completa")
                print(f"    - Passou em Monte Carlo (robusta)")
            else:
                print(f"  [CONDICIONAL] Estrategia pode ser usada, mas robustez questionavel")
        else:
            print(f"  [REVISAR] Estrategia precisa de mais validacao")
    else:
        print(f"  [REPROVADA] Estrategia nao generaliza bem")
        print(f"    - Continue evolucao por mais geracoes")
        print(f"    - Aumente populacao")
        print(f"    - Ajuste filtros")
    
    print("\n" + "=" * 70)
    print("[OK] EVOLUCAO CONCLUIDA!")
    print("=" * 70)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n[ERRO] Erro durante execucao: {e}")
        import traceback
        traceback.print_exc()
