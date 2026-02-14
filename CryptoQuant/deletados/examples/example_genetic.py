"""
Exemplo de Uso - Quant Factory Fase 2: Motor Genético

Demonstra o uso completo do sistema de Programação Genética para evolução de estratégias.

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
    from CryptoQuant.genome import create_toolbox, create_primitive_set, compile_to_numba
    from CryptoQuant.simulation import evaluate_strategy_fitness, VectorBTBacktester
    from CryptoQuant.physics_lab import (
        calculate_hurst_exponent,
        calculate_shannon_entropy,
        classify_market_regime
    )
    from deap import tools
except ImportError as e:
    print("=" * 60)
    print("[ERRO] ERRO DE IMPORTACAO")
    print("=" * 60)
    
    # Detecta se está executando de dentro de CryptoQuant
    from pathlib import Path
    current_dir = Path.cwd()
    
    if current_dir.name == "CryptoQuant":
        print("\n[AVISO] Voce esta executando de dentro do diretorio CryptoQuant.")
        print("\nSOLUÇÃO: Execute do diretório PAI (CryptoCrazy):")
        print("  cd ..")
        print("  python CryptoQuant/example_genetic.py")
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
from datetime import datetime, timedelta
import random


def generate_sample_data(n_points: int = 1000) -> dict:
    """
    Gera dados sintéticos de mercado para demonstração.
    
    Args:
        n_points: Número de pontos de dados
        
    Returns:
        Dicionário com dados de mercado (open, high, low, close, volume)
    """
    np.random.seed(42)
    
    # Gera preços com tendência e ruído
    trend = np.linspace(100, 150, n_points)
    noise = np.cumsum(np.random.randn(n_points) * 2.0)
    close = trend + noise
    
    # Gera OHLC
    high = close + np.abs(np.random.randn(n_points) * 1.5)
    low = close - np.abs(np.random.randn(n_points) * 1.5)
    open_price = close + np.random.randn(n_points) * 0.5
    volume = np.random.randint(1000, 10000, n_points)
    
    # Calcula indicadores básicos
    data = {
        'open': open_price,
        'high': high,
        'low': low,
        'close': close,
        'volume': volume.astype(float),
    }
    
    # Adiciona indicadores de física (opcional, mas recomendado)
    try:
        hurst = calculate_hurst_exponent(close, method="R/S")
        entropy = calculate_shannon_entropy(close, window=min(252, n_points//2))
        data['hurst'] = np.full(n_points, hurst)  # Valor constante para simplicidade
        data['entropy'] = entropy
    except Exception:
        pass  # Se falhar, continua sem física
    
    return data


def example_simple_evolution():
    """Exemplo simplificado de evolução genética."""
    print("=" * 60)
    print("EXEMPLO: Evolução Genética de Estratégias")
    print("=" * 60)
    
    # 1. Gera dados sintéticos
    print("\n1. Gerando dados sintéticos...")
    data = generate_sample_data(n_points=500)
    prices = data['close']
    print(f"   [OK] Dados gerados: {len(prices)} pontos")
    
    # 2. Cria primitive set
    print("\n2. Configurando DEAP com STGP...")
    pset = create_primitive_set(include_physics=True, include_technical=True)
    print(f"   [OK] Primitive set criado com {len(pset.primitives)} primitivas e {len(pset.terminals)} terminais")
    
    # 3. Cria toolbox
    print("\n3. Criando toolbox do DEAP...")
    toolbox = create_toolbox(pset, min_tree_height=2, max_tree_height=4)
    
    # Define função de fitness
    def evaluate(individual):
        """Função de fitness para o algoritmo genético."""
        try:
            # Compila estratégia
            strategy_func = compile_to_numba(individual, pset)
            
            # Avalia fitness
            fitness = evaluate_strategy_fitness(
                strategy_func=strategy_func,
                data=data,
                prices=prices,
                fees=0.001,
                apply_physics_filters=True,
                min_trades=5
            )
            return fitness
        except Exception as e:
            return (-1000.0,)  # Fitness muito baixo em caso de erro
    
    toolbox.register("evaluate", evaluate)
    
    print("   [OK] Toolbox configurado")
    
    # 4. Cria população inicial
    print("\n4. Criando população inicial...")
    population_size = 20
    population = toolbox.population(n=population_size)
    print(f"   [OK] Populacao criada: {population_size} individuos")
    
    # 5. Avalia população inicial
    print("\n5. Avaliando população inicial...")
    fitnesses = list(map(toolbox.evaluate, population))
    for ind, fit in zip(population, fitnesses):
        ind.fitness.values = fit
    
    # Mostra estatísticas
    record = toolbox.stats.compile(population)
    print(f"   Fitness médio: {record['avg']:.4f}")
    print(f"   Fitness máximo: {record['max']:.4f}")
    
    # 6. Evolução (algumas gerações)
    print("\n6. Executando evolução (3 gerações)...")
    n_generations = 3
    
    for gen in range(n_generations):
        # Seleciona próxima geração
        offspring = toolbox.select(population, len(population))
        offspring = list(map(toolbox.clone, offspring))
        
        # Aplica crossover e mutação
        for child1, child2 in zip(offspring[::2], offspring[1::2]):
            if random.random() < 0.7:  # Probabilidade de crossover
                toolbox.mate(child1, child2)
                del child1.fitness.values
                del child2.fitness.values
        
        for mutant in offspring:
            if random.random() < 0.3:  # Probabilidade de mutação
                toolbox.mutate(mutant)
                del mutant.fitness.values
        
        # Avalia novos indivíduos
        invalid_ind = [ind for ind in offspring if not ind.fitness.valid]
        fitnesses = map(toolbox.evaluate, invalid_ind)
        for ind, fit in zip(invalid_ind, fitnesses):
            ind.fitness.values = fit
        
        # Substitui população
        population[:] = offspring
        
        # Estatísticas
        record = toolbox.stats.compile(population)
        print(f"   Geração {gen + 1}: Fitness médio = {record['avg']:.4f}, Máximo = {record['max']:.4f}")
    
    # 7. Mostra melhor estratégia
    print("\n7. Melhor estratégia encontrada:")
    best_ind = tools.selBest(population, 1)[0]
    print(f"   Fitness: {best_ind.fitness.values[0]:.4f}")
    print(f"   Árvore: {str(best_ind)[:200]}...")  # Primeiros 200 caracteres
    
    # 8. Testa melhor estratégia
    print("\n8. Testando melhor estratégia...")
    try:
        best_strategy = compile_to_numba(best_ind, pset)
        entries = best_strategy(data)
        
        backtester = VectorBTBacktester(prices, fees=0.001)
        portfolio = backtester.run_backtest(entries)
        metrics = backtester.get_metrics()
        
        print(f"   Total Return: {metrics['total_return']*100:.2f}%")
        print(f"   Sharpe Ratio: {metrics['sharpe_ratio']:.4f}")
        print(f"   Max Drawdown: {metrics['max_drawdown']*100:.2f}%")
        print(f"   Win Rate: {metrics['win_rate']*100:.2f}%")
        print(f"   Número de Trades: {metrics['num_trades']}")
    except Exception as e:
        print(f"   [AVISO] Erro ao testar estrategia: {e}")
    
    print("\n" + "=" * 60)
    print("[OK] EXEMPLO CONCLUIDO!")
    print("=" * 60)
    print("\nNota: Este é um exemplo simplificado com poucas gerações.")
    print("Em produção, use mais gerações (50-200+) e população maior (100-500+).")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("QUANT FACTORY - FASE 2: MOTOR GENÉTICO")
    print("=" * 60)
    
    try:
        example_simple_evolution()
    except Exception as e:
        print(f"\n[ERRO] Erro durante execucao: {e}")
        import traceback
        traceback.print_exc()
