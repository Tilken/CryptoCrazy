"""
Exemplo de Uso - Quant Factory Fase 5: Operação em Produção

Demonstra o uso completo do sistema de produção: execução, monitoramento e alertas.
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
    from CryptoQuant.production import PortfolioManager, StrategyExecutor, AlertManager
    from CryptoQuant.genome import create_primitive_set, create_toolbox, compile_to_numba
    from deap import creator, base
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
import time


def generate_market_data(n_points: int = 100) -> tuple:
    """Gera dados de mercado sintéticos."""
    np.random.seed(42)
    
    # Gera preços com tendência
    base_price = 100.0
    returns = np.random.randn(n_points) * 0.02  # 2% volatilidade diária
    prices = base_price * np.exp(np.cumsum(returns))
    
    # Dados OHLC
    data = {
        'open': np.roll(prices, 1),
        'high': prices * (1 + np.abs(np.random.randn(n_points) * 0.01)),
        'low': prices * (1 - np.abs(np.random.randn(n_points) * 0.01)),
        'close': prices,
        'volume': np.random.randint(1000, 10000, n_points).astype(float)
    }
    
    data['open'][0] = base_price
    
    return data, prices


def create_simple_strategy(pset, toolbox):
    """Cria uma estratégia simples para demonstração."""
    from deap import creator, base
    
    if not hasattr(creator, "Individual"):
        creator.create("FitnessMax", base.Fitness, weights=(1.0,))
        creator.create("Individual", base.tree, fitness=creator.FitnessMax)
    
    individual = toolbox.individual()
    strategy_func = compile_to_numba(individual, pset)
    return strategy_func


def example_production_system():
    """Exemplo completo de sistema de produção."""
    print("=" * 60)
    print("FASE 5: OPERACAO EM PRODUCAO")
    print("=" * 60)
    
    # 1. Configuração inicial
    print("\n1. Configurando sistema de producao...")
    total_capital = 100000.0  # $100k
    
    manager = PortfolioManager(
        total_capital=total_capital,
        max_position_size=0.1,  # 10% por posição
        slippage=0.001,  # 0.1% slippage
        fees=0.001  # 0.1% fees
    )
    
    print(f"   [OK] Portfolio Manager inicializado")
    print(f"   Capital total: ${total_capital:,.2f}")
    
    # 2. Cria estratégias
    print("\n2. Criando estrategias...")
    pset = create_primitive_set(include_physics=False, include_technical=False)
    toolbox = create_toolbox(pset, min_tree_height=2, max_tree_height=3)
    
    n_strategies = 3
    strategies = {}
    
    for i in range(n_strategies):
        strategy_id = f"Strategy_{i+1}"
        strategy_func = create_simple_strategy(pset, toolbox)
        
        manager.register_strategy(
            strategy_id=strategy_id,
            strategy_func=strategy_func,
            symbol="BTC/USD",
            capital=total_capital / n_strategies
        )
        
        strategies[strategy_id] = strategy_func
        print(f"   [OK] {strategy_id} criada")
    
    # 3. Simula operação em tempo real
    print("\n3. Simulando operacao em tempo real (10 ciclos)...")
    print("   " + "-" * 56)
    
    data, prices = generate_market_data(n_points=100)
    
    for cycle in range(10):
        # Seleciona ponto aleatório dos dados
        idx = random.randint(10, len(prices) - 1)
        
        # Prepara dados para estratégias
        cycle_data = {}
        for key, values in data.items():
            cycle_data[key] = values[:idx+1]
        
        # Preço atual
        current_price = prices[idx]
        prices_dict = {"BTC/USD": current_price}
        
        # Executa ciclo
        summary = manager.run_cycle(
            data=cycle_data,
            prices=prices_dict,
            timestamp=datetime.now()
        )
        
        # Mostra resumo
        print(f"\n   Ciclo {cycle + 1}:")
        print(f"     Capital usado: ${summary['capital_used']:,.2f}")
        print(f"     P&L total: ${summary['total_pnl']:,.2f} ({summary['total_return_pct']:.2f}%)")
        print(f"     Posicoes abertas: {summary['num_positions']}")
        
        if summary['positions']:
            for pos in summary['positions']:
                print(f"       {pos['strategy_id']}: {pos['quantity']:.4f} @ ${pos['entry_price']:.2f} "
                      f"(P&L: ${pos['unrealized_pnl']:,.2f})")
        
        # Pequena pausa para simular tempo real
        time.sleep(0.1)
    
    # 4. Resumo final
    print("\n4. Resumo final:")
    print("   " + "-" * 56)
    final_summary = manager.get_portfolio_summary()
    
    perf = final_summary['performance']['portfolio']
    print(f"\n   Performance do Portfolio:")
    print(f"     Retorno total: {perf['total_return']*100:.2f}%")
    print(f"     Sharpe Ratio: {perf['sharpe_ratio']:.2f}")
    print(f"     Max Drawdown: {perf['max_drawdown']*100:.2f}%")
    print(f"     Win Rate: {perf['win_rate']*100:.2f}%")
    print(f"     Numero de trades: {perf['num_trades']}")
    
    print(f"\n   Alertas:")
    alert_stats = final_summary['alert_stats']
    print(f"     Total de alertas: {alert_stats['total_alerts']}")
    for level, count in alert_stats['by_level'].items():
        if count > 0:
            print(f"     {level}: {count}")
    
    print("\n" + "=" * 60)
    print("[OK] OPERACAO EM PRODUCAO CONCLUIDA!")
    print("=" * 60)


def example_executor_only():
    """Exemplo isolado do executor."""
    print("\n" + "=" * 60)
    print("EXEMPLO: Strategy Executor")
    print("=" * 60)
    
    executor = StrategyExecutor(
        capital_per_strategy={"Strategy_1": 10000.0},
        max_position_size=0.1
    )
    
    # Simula alguns sinais
    print("\nSimulando execucao de sinais...")
    
    # Sinal de compra
    order1 = executor.execute_signal(
        strategy_id="Strategy_1",
        symbol="BTC/USD",
        signal=True,
        current_price=50000.0
    )
    
    if order1:
        executor.fill_order(order1.order_id)
        print(f"   [OK] Ordem de compra executada: {order1.quantity:.4f} BTC")
    
    # Atualiza preço
    executor.update_positions({"BTC/USD": 51000.0})
    
    # Mostra posição
    positions = executor.get_positions()
    if positions:
        pos = positions[0]
        print(f"   Posicao atual: {pos.quantity:.4f} BTC @ ${pos.entry_price:.2f}")
        print(f"   P&L nao realizado: ${pos.unrealized_pnl:,.2f}")
    
    # Sinal de venda
    order2 = executor.execute_signal(
        strategy_id="Strategy_1",
        symbol="BTC/USD",
        signal=False,
        current_price=51000.0
    )
    
    if order2:
        executor.fill_order(order2.order_id)
        print(f"   [OK] Ordem de venda executada")
        print(f"   P&L total: ${executor.get_total_pnl():,.2f}")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("QUANT FACTORY - FASE 5: OPERACAO EM PRODUCAO")
    print("=" * 60)
    
    try:
        example_production_system()
        example_executor_only()
        
        print("\n" + "=" * 60)
        print("[OK] TODOS OS EXEMPLOS EXECUTADOS COM SUCESSO!")
        print("=" * 60)
        
    except Exception as e:
        print(f"\n[ERRO] Erro durante execucao: {e}")
        import traceback
        traceback.print_exc()
