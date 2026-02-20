"""
Rolling Walk-Forward Validation.

Gera janelas deslizantes de treino/teste para validacao robusta.

Exemplo com n_windows=3, train_ratio=0.70, 1000 barras:
  Janela 1: Train [0,   466] Test [466,  666]
  Janela 2: Train [166, 633] Test [633,  833]
  Janela 3: Train [333, 800] Test [800, 1000]

As janelas se sobrepom no treino mas NAO no teste (cada barra de teste
aparece em no maximo 1 janela), garantindo avaliacao OOS independente.
"""
from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class WalkForwardConfig:
    """Configuracao para rolling walk-forward."""

    n_windows: int = 3          # Numero de janelas de teste
    train_ratio: float = 0.70   # % de treino por janela
    aggregation: str = "mean"   # "mean" | "min" | "median"

    def __post_init__(self):
        self.n_windows = max(1, min(self.n_windows, 10))
        self.train_ratio = max(0.50, min(self.train_ratio, 0.90))
        if self.aggregation not in ("mean", "min", "median"):
            self.aggregation = "mean"


def generate_walk_forward_windows(
    n_total: int,
    config: WalkForwardConfig,
) -> List[Tuple[int, int, int, int]]:
    """
    Gera janelas de walk-forward.

    As janelas de TESTE nao se sobrepom entre si.
    Cada janela de treino inclui dados anteriores ao teste.

    Args:
        n_total: Numero total de barras no dataset
        config: Configuracao walk-forward

    Returns:
        Lista de (train_start, train_end, test_start, test_end)
        onde train_end == test_start e os intervalos sao [start, end)
    """
    n_windows = config.n_windows
    train_ratio = config.train_ratio

    if n_windows <= 1:
        # Fallback: split unico
        split = int(n_total * train_ratio)
        return [(0, split, split, n_total)]

    # Divide o dataset em n_windows segmentos de teste iguais
    # Cada segmento de teste corresponde a uma fatia unica do final
    # O treino eh tudo antes do teste para cada janela

    # Tamanho total de teste = (1 - train_ratio) * n_total
    test_total = int(n_total * (1.0 - train_ratio))
    test_per_window = max(20, test_total // n_windows)

    windows = []
    for i in range(n_windows):
        # Teste: janelas sequenciais nao-sobrepostas do final do dataset
        test_end = n_total - (n_windows - 1 - i) * test_per_window
        test_start = test_end - test_per_window

        # Treino: tudo antes do teste
        train_start = 0
        train_end = test_start

        # Garante que treino tem tamanho minimo
        if train_end - train_start < 200:
            continue

        windows.append((train_start, train_end, test_start, test_end))

    if not windows:
        # Fallback
        split = int(n_total * train_ratio)
        return [(0, split, split, n_total)]

    return windows
