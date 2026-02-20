from .kalman_fair import KalmanFairStrategy
from .regime_filter import RegimeFilterStrategy
from .combined import CombinedStrategy

STRATEGIES = {
    "kalman_fair": KalmanFairStrategy,
    "regime_filter": RegimeFilterStrategy,
    "combined": CombinedStrategy,
}

def get_strategy(name: str, params: dict):
    if name not in STRATEGIES:
        raise ValueError(f"Estratégia desconhecida: {name}. Disponíveis: {list(STRATEGIES.keys())}")
    return STRATEGIES[name](params)
