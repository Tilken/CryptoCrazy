"""
Primitives Module - Definição de Primitivas e Terminais para GP

Define os blocos de construção (Building Blocks) para evolução de estratégias:
- Terminais: Dados de mercado, indicadores técnicos, constantes
- Primitivas: Operadores lógicos, comparações, funções de estado
"""

import operator
from typing import Any, Callable
import numpy as np


# ============================================================================
# PRIMITIVAS LÓGICAS E COMPARAÇÃO
# ============================================================================

def protected_div(left: float, right: float) -> float:
    """Divisão protegida (evita divisão por zero)."""
    if abs(right) < 1e-10:
        return 1.0
    return left / right


def protected_log(x: float) -> float:
    """Logaritmo protegido (evita log de valores negativos ou zero)."""
    if x <= 0:
        return 0.0
    return np.log(x)


def crossover(series1: np.ndarray, series2: np.ndarray) -> np.ndarray:
    """
    Detecta cruzamento de duas séries (series1 cruza acima de series2).
    
    Retorna array booleano onde True indica que series1 cruzou acima de series2.
    """
    if len(series1) != len(series2):
        raise ValueError("Séries devem ter o mesmo comprimento")
    
    # Diferença entre séries
    diff = series1 - series2
    # Cruzamento ocorre quando diff muda de negativo para positivo
    crossover_signal = (diff > 0) & (np.roll(diff, 1) <= 0)
    crossover_signal[0] = False  # Primeiro elemento não tem anterior
    return crossover_signal.astype(bool)


def crossunder(series1: np.ndarray, series2: np.ndarray) -> np.ndarray:
    """
    Detecta cruzamento para baixo (series1 cruza abaixo de series2).
    
    Retorna array booleano onde True indica que series1 cruzou abaixo de series2.
    """
    if len(series1) != len(series2):
        raise ValueError("Séries devem ter o mesmo comprimento")
    
    diff = series1 - series2
    # Cruzamento para baixo ocorre quando diff muda de positivo para negativo
    crossunder_signal = (diff < 0) & (np.roll(diff, 1) >= 0)
    crossunder_signal[0] = False
    return crossunder_signal.astype(bool)


# ============================================================================
# DICIONÁRIO DE PRIMITIVAS
# ============================================================================

# Primitivas Aritméticas
PRIMITIVE_ARITHMETIC = {
    'add': (operator.add, [float, float], float),
    'sub': (operator.sub, [float, float], float),
    'mul': (operator.mul, [float, float], float),
    'div': (protected_div, [float, float], float),
    'abs': (np.abs, [float], float),
    'neg': (operator.neg, [float], float),
    'log': (protected_log, [float], float),
    'sqrt': (np.sqrt, [float], float),
    'pow': (np.power, [float, float], float),
}

# Primitivas de Comparação (escalares) - usadas como base para wrappers vetorizados
PRIMITIVE_COMPARISON = {
    'gt': (operator.gt, [float, float], bool),
    'lt': (operator.lt, [float, float], bool),
    'ge': (operator.ge, [float, float], bool),
    'le': (operator.le, [float, float], bool),
    'eq': (operator.eq, [float, float], bool),
    'ne': (operator.ne, [float, float], bool),
}


def logical_and(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Operador lógico AND vetorizado."""
    return np.logical_and(a.astype(bool), b.astype(bool))


def logical_or(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Operador lógico OR vetorizado."""
    return np.logical_or(a.astype(bool), b.astype(bool))


def logical_xor(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Operador lógico XOR vetorizado."""
    return np.logical_xor(a.astype(bool), b.astype(bool))


def logical_not(a: np.ndarray) -> np.ndarray:
    """Operador lógico NOT vetorizado."""
    return np.logical_not(a.astype(bool))


def vector_if_then_else(cond: np.ndarray, out1: np.ndarray, out2: np.ndarray) -> np.ndarray:
    """
    If-Then-Else vetorizado.

    Args:
        cond: Array booleano de condição
        out1: Array de saída quando cond é True
        out2: Array de saída quando cond é False
    """
    if cond is None:
        return out2
    # Garante comprimentos compatíveis
    lengths = [len(x) for x in (cond, out1, out2) if isinstance(x, np.ndarray)]
    if not lengths:
        return np.array([])
    min_len = min(lengths)
    c = cond[:min_len].astype(bool)
    a = out1[:min_len]
    b = out2[:min_len]
    return np.where(c, a, b)


# Primitivas Lógicas (nomes seguros para código Python)
PRIMITIVE_LOGICAL = {
    'logical_and': (logical_and, [bool, bool], bool),
    'logical_or': (logical_or, [bool, bool], bool),
    'logical_not': (logical_not, [bool], bool),
    'logical_xor': (logical_xor, [bool, bool], bool),
    'v_if': (vector_if_then_else, [bool, bool, bool], bool),
}

# Primitivas de Séries Temporais
PRIMITIVE_SERIES = {
    'crossover': (crossover, [np.ndarray, np.ndarray], np.ndarray),
    'crossunder': (crossunder, [np.ndarray, np.ndarray], np.ndarray),
}

# Combinação de todas as primitivas
ALL_PRIMITIVES = {
    **PRIMITIVE_ARITHMETIC,
    **PRIMITIVE_COMPARISON,
    **PRIMITIVE_LOGICAL,
    **PRIMITIVE_SERIES,
}


def get_primitive_set() -> dict:
    """
    Retorna dicionário completo de primitivas para uso no DEAP.
    
    Returns:
        Dicionário com nome da primitiva como chave e tupla (função, tipos_input, tipo_output)
    """
    return ALL_PRIMITIVES.copy()
