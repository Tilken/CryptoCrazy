"""
Compiler Module - Compilação de Árvores GP para Funções Numba

Transforma árvores DEAP em funções compiladas via Numba para execução rápida
em backtesting vetorizado com VectorBT.
"""

import numpy as np
from typing import Callable, Any
from deap import gp

# Tenta importar Numba (opcional - não disponível para Python 3.14+)
try:
    from numba import jit, types
    from numba.typed import Dict
    HAS_NUMBA = True
except ImportError:
    HAS_NUMBA = False
    # Define funções dummy para compatibilidade
    def jit(*args, **kwargs):
        def decorator(func):
            return func  # Retorna função sem compilação
        return decorator


def compile_to_numba(individual: gp.PrimitiveTree, pset: gp.PrimitiveSetTyped) -> Callable:
    """
    Compila uma árvore GP em uma função otimizada.
    
    NOTA: Numba não suporta compilar funções que dependem de objetos DEAP
    (individual, pset) ou dicts complexos. Esta função compila a árvore GP
    primeiro e retorna uma função Python pura otimizada.
    
    Args:
        individual: Árvore GP (PrimitiveTree) do DEAP
        pset: PrimitiveSetTyped usado para criar a árvore
        
    Returns:
        Função que aceita dict de dados e retorna array booleano de sinais
    """
    # Compila a árvore GP primeiro (fora da função wrapper)
    # Isso retorna uma função Python pura que pode ser chamada
    gp_func = gp.compile(individual, pset)
    
    def compiled_function(data: dict) -> np.ndarray:
        """
        Função que avalia a estratégia GP compilada.
        
        Args:
            data: Dicionário com dados de mercado e indicadores
            
        Returns:
            Array booleano com sinais de entrada (True = comprar)
        """
        try:
            # Avalia a árvore GP compilada
            result = gp_func(data)
            
            # Garante que o resultado é um array booleano
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([], dtype=bool)
            
            # Normaliza resultado para array e limpa NaN/inf
            if isinstance(result, bool):
                # Se for um único booleano, cria array com esse valor
                arr = np.full(len(close), result, dtype=bool)
                return arr
            elif isinstance(result, np.ndarray):
                # Garante que tem o mesmo tamanho
                if len(result) != len(close):
                    # Ajusta tamanho
                    if len(result) > len(close):
                        result = result[:len(close)]
                    else:
                        # Preenche com False
                        padded = np.zeros(len(close), dtype=bool)
                        padded[:len(result)] = result.astype(bool)
                        result = padded
                return np.nan_to_num(result.astype(bool))
            else:
                # Tenta converter para array
                arr = np.full(len(close), bool(result), dtype=bool)
                return arr
        except:
            # Em caso de erro, retorna array de False (não operar)
            close = data.get('close', np.array([]))
            return np.zeros(len(close), dtype=bool) if len(close) > 0 else np.array([], dtype=bool)
    
    # NOTA: Não tentamos compilar com Numba porque:
    # 1. A função trabalha com dicts (não suportado bem pelo Numba)
    # 2. A função gp_func já foi compilada pelo DEAP
    # 3. O overhead de chamar gp_func é mínimo comparado ao backtesting
    return compiled_function


def compile_to_lambda(individual: gp.PrimitiveTree, pset: gp.PrimitiveSetTyped) -> Callable:
    """
    Compila árvore GP em função lambda Python (sem Numba).
    
    Útil quando Numba não está disponível ou para debugging.
    
    Args:
        individual: Árvore GP
        pset: PrimitiveSetTyped
        
    Returns:
        Função lambda que aceita dict e retorna array booleano
    """
    func = gp.compile(individual, pset)
    
    def lambda_func(data: dict) -> np.ndarray:
        """Função lambda que avalia a estratégia."""
        try:
            result = func(data)
            
            # Normaliza resultado para array booleano
            if isinstance(result, bool):
                close = data.get('close', np.array([]))
                return np.full(len(close), result, dtype=bool)
            elif isinstance(result, np.ndarray):
                return result.astype(bool)
            else:
                close = data.get('close', np.array([]))
                return np.full(len(close), bool(result), dtype=bool)
        except Exception:
            close = data.get('close', np.array([]))
            return np.zeros(len(close), dtype=bool)
    
    return lambda_func


def validate_tree(individual: gp.PrimitiveTree, pset: gp.PrimitiveSetTyped) -> bool:
    """
    Valida se uma árvore GP é sintaticamente correta.
    
    Args:
        individual: Árvore GP a validar
        pset: PrimitiveSetTyped
        
    Returns:
        True se válida, False caso contrário
    """
    try:
        func = gp.compile(individual, pset)
        # Testa com dados dummy
        dummy_data = {
            'open': np.array([100.0]),
            'high': np.array([101.0]),
            'low': np.array([99.0]),
            'close': np.array([100.5]),
            'volume': np.array([1000.0])
        }
        result = func(dummy_data)
        return True
    except Exception:
        return False
