"""
src - Módulos do Framework de Backtest DeFi.

- math_core: UniswapPosition, IL, fees
- data_engine: fetch_pair_data (Binance, LST, Stable)
- strategy: StrategyConfig por categoria
- backtester: motor de simulação
"""

from src.math_core import UniswapPosition, calculate_impermanent_loss
from src.data_engine import fetch_pair_data
from src.strategy import StrategyConfig, get_strategy_config
from src.backtester import run_backtest

__all__ = [
    "UniswapPosition",
    "calculate_impermanent_loss",
    "fetch_pair_data",
    "StrategyConfig",
    "get_strategy_config",
    "run_backtest",
]
