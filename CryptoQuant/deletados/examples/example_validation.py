"""
Exemplo de Uso - Quant Factory Fase 3: Validação Estatística Avançada

Demonstra o uso completo da validação estatística (CPCV + DSR) com requisito
de mínimo 1 trade por semana por estratégia.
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
    from CryptoQuant.genome import create_primitive_set, create_toolbox, compile_to_numba
    from CryptoQuant.validation import validate_strategy, calculate_dsr
    from CryptoQuant.simulation import VectorBTBacktester
    from CryptoQuant.physics_lab import calculate_hurst_exponent, calculate_shannon_entropy
    from deap import tools
except ImportError as e:
    print("=" * 60)
    print("[ERRO] ERRO DE IMPORTACAO")
    print("=" * 60)
    print(f"\nDetalhes: {e}")
    print("\nExecute: pip install -e .")
    sys.exit(1)

import numpy as np
import pandas as pd
from datetime import datetime, timedelta
import random


def generate_sample_data_with_timestamps(n_points: int = 1000) -> tuple:
    """
    Gera dados sintéticos com timestamps para cálculo de trades por semana.
    """
    np.random.seed(42)
    
    # Gera timestamps diários
    start_date = datetime(2023, 1, 1)
    timestamps = [start_date + timedelta(days=i) for i in range(n_points)]
    
    # Gera preços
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


def example_validation():
    """Exemplo de validação completa de estratégia."""
    print("=" * 60)
    print("FASE 3: VALIDACAO ESTATISTICA AVANCADA")
    print("=" * 60)
    
    # 1. Gera dados
    print("\n1. Gerando dados sinteticos com timestamps...")
    data, prices, timestamps = generate_sample_data_with_timestamps(n_points=500)
    print(f"   [OK] Dados gerados: {len(prices)} pontos")
    print(f"   Periodo: {timestamps[0]} a {timestamps[-1]}")
    
    # 2. Cria estratégia simples (exemplo)
    print("\n2. Criando estrategia de exemplo...")
    pset = create_primitive_set(include_physics=True, include_technical=True)
    toolbox = create_toolbox(pset, min_tree_height=2, max_tree_height=4)
    
    # Cria uma estratégia simples manualmente para demonstração
    # Em produção, isso viria da evolução genética
    from deap import gp, creator
    if not hasattr(creator, "Individual"):
        from deap import base
        creator.create("FitnessMax", base.Fitness, weights=(1.0,))
        creator.create("Individual", gp.PrimitiveTree, fitness=creator.FitnessMax)
    
    # Gera uma estratégia aleatória
    individual = toolbox.individual()
    strategy_func = compile_to_numba(individual, pset)
    print(f"   [OK] Estrategia criada: {str(individual)[:100]}...")
    
    # 3. Validação completa (com configuração mais rápida para exemplo)
    print("\n3. Executando validacao completa (CPCV + DSR)...")
    print("   Requisito: Minimo 1 trade por semana")
    print("   [AVISO] Usando configuracao rapida para exemplo (menos splits)")
    
    validation_results = validate_strategy(
        strategy_func=strategy_func,
        data=data,
        prices=prices,
        timestamps=timestamps,
        fees=0.001,
        num_tests=100,  # Simula 100 estratégias testadas
        min_trades_per_week=1.0,  # Requisito do usuário
        min_sharpe=0.5,
        min_confidence=0.95,
        apply_physics_filters=True,
        cpcv_n_groups=4,  # Menos grupos = menos splits = mais rápido
        cpcv_test_size=1  # Apenas 1 grupo de teste = mais rápido
    )
    
    # 4. Mostra resultados
    print("\n" + validation_results['summary'])
    
    # 5. Análise detalhada
    print("\n4. Analise detalhada:")
    cpcv = validation_results['cpcv_results']
    dsr = validation_results['dsr_results']
    
    print(f"\n   [CPCV] Distribuicao de Sharpe Ratios:")
    if len(cpcv['sharpe_ratios']) > 0:
        sharpe_array = np.array(cpcv['sharpe_ratios'])
        print(f"     Media: {np.mean(sharpe_array):.4f}")
        print(f"     Mediana: {np.median(sharpe_array):.4f}")
        print(f"     Minimo: {np.min(sharpe_array):.4f}")
        print(f"     Maximo: {np.max(sharpe_array):.4f}")
        print(f"     Percentil 5%: {np.percentile(sharpe_array, 5):.4f}")
        print(f"     Percentil 95%: {np.percentile(sharpe_array, 95):.4f}")
    
    print(f"\n   [DSR] Ajuste para Multiple Testing:")
    print(f"     Sharpe observado: {cpcv['mean_sharpe']:.4f}")
    print(f"     DSR (ajustado): {dsr['dsr']:.4f}")
    print(f"     Probabilidade de sorte: {dsr['p_value']*100:.2f}%")
    print(f"     Confianca de habilidade: {dsr['confidence']*100:.2f}%")
    
    # 6. Recomendação
    print("\n5. Recomendacao:")
    if validation_results['passed']:
        print("   [APROVADA] Estrategia passou em todos os testes!")
        print("   Pode ser considerada para operacao em producao.")
    else:
        print("   [REPROVADA] Estrategia nao passou na validacao.")
        if not cpcv['passed']:
            print("   - CPCV falhou: Sharpe medio muito baixo ou cauda inferior ruim")
        if not dsr['passed_validation']:
            print("   - DSR falhou: Alta probabilidade de sorte (p-value alto)")
        if not validation_results['trades_per_week_ok']:
            print(f"   - Frequencia: {cpcv['trades_per_week']:.2f} trades/semana < 1.0 requerido")
    
    print("\n" + "=" * 60)
    print("[OK] VALIDACAO CONCLUIDA!")
    print("=" * 60)


def example_dsr_only():
    """Exemplo de cálculo de DSR isolado."""
    print("\n" + "=" * 60)
    print("EXEMPLO: Deflated Sharpe Ratio (DSR)")
    print("=" * 60)
    
    # Simula diferentes cenários
    scenarios = [
        {"sharpe": 2.0, "num_tests": 10, "name": "Poucos testes, Sharpe alto"},
        {"sharpe": 2.0, "num_tests": 1000, "name": "Muitos testes, Sharpe alto"},
        {"sharpe": 0.8, "num_tests": 10, "name": "Poucos testes, Sharpe medio"},
        {"sharpe": 0.8, "num_tests": 1000, "name": "Muitos testes, Sharpe medio"},
    ]
    
    for scenario in scenarios:
        print(f"\n{scenario['name']}:")
        dsr_result = calculate_dsr(
            sharpe_ratio=scenario['sharpe'],
            num_tests=scenario['num_tests'],
            num_observations=252
        )
        
        print(f"  Sharpe observado: {scenario['sharpe']:.2f}")
        print(f"  DSR (ajustado): {dsr_result['dsr']:.4f}")
        print(f"  Confianca: {dsr_result['confidence']*100:.2f}%")
        print(f"  Passou (95%): {'SIM' if dsr_result['passed'] else 'NAO'}")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("QUANT FACTORY - FASE 3: VALIDACAO ESTATISTICA")
    print("=" * 60)
    
    try:
        example_validation()
        example_dsr_only()
        
        print("\n" + "=" * 60)
        print("[OK] TODOS OS EXEMPLOS EXECUTADOS COM SUCESSO!")
        print("=" * 60)
        
    except Exception as e:
        print(f"\n[ERRO] Erro durante execucao: {e}")
        import traceback
        traceback.print_exc()
