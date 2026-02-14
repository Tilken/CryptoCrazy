"""
Deflated Sharpe Ratio (DSR)

Implementação do Deflated Sharpe Ratio conforme descrito em "The Sharpe Ratio Efficient Frontier"
por Marcos Lopez de Prado. O DSR ajusta o Sharpe Ratio para compensar o viés de seleção
(multiple testing problem).

Referência: Lopez de Prado, M. (2016). The Sharpe Ratio Efficient Frontier.
"""

import numpy as np
from scipy import stats
from typing import Dict, Any, Optional


def calculate_dsr(
    sharpe_ratio: float,
    num_tests: int,
    num_observations: int,
    skewness: float = 0.0,
    kurtosis: float = 3.0,
    confidence_level: float = 0.95
) -> Dict[str, Any]:
    """
    Calcula o Deflated Sharpe Ratio (DSR) e probabilidade de confiança.
    
    O DSR ajusta o Sharpe Ratio observado considerando:
    1. O número de testes realizados (viés de seleção)
    2. A não-normalidade dos retornos (assimetria e curtose)
    3. O número de observações
    
    Args:
        sharpe_ratio: Sharpe Ratio observado
        num_tests: Número de estratégias/testes realizados
        num_observations: Número de observações (barras) usadas no cálculo
        skewness: Assimetria dos retornos (padrão: 0 = normal)
        kurtosis: Curtose dos retornos (padrão: 3 = normal)
        confidence_level: Nível de confiança desejado (padrão: 0.95 = 95%)
        
    Returns:
        Dicionário com:
        - dsr: Deflated Sharpe Ratio
        - p_value: Probabilidade de que o Sharpe seja devido à sorte
        - confidence: Nível de confiança (probabilidade de habilidade)
        - passed: Se passou no teste (confidence >= confidence_level)
    """
    if num_observations < 2:
        return {
            'dsr': -np.inf,
            'p_value': 1.0,
            'confidence': 0.0,
            'passed': False
        }
    
    # Ajusta para não-normalidade
    # Fórmula do DSR com correção de skewness e kurtosis
    # Variança ajustada do Sharpe Ratio
    variance_adj = (1 - skewness * sharpe_ratio + 
                   (kurtosis - 1) / 4 * sharpe_ratio ** 2) / (num_observations - 1)
    
    if variance_adj <= 0:
        variance_adj = 1.0 / (num_observations - 1)
    
    std_adj = np.sqrt(variance_adj)
    
    # Calcula o Sharpe esperado sob hipótese nula (ruído)
    # Usa a distribuição do máximo de N variáveis normais
    # Aproximação: E[max(X1, ..., Xn)] ≈ sqrt(2 * log(n)) para n grande
    if num_tests > 1:
        expected_max_sharpe = std_adj * np.sqrt(2 * np.log(num_tests))
    else:
        expected_max_sharpe = 0.0
    
    # DSR: Sharpe ajustado menos o esperado por sorte
    dsr = sharpe_ratio - expected_max_sharpe
    
    # Calcula p-value usando distribuição normal
    # H0: Sharpe observado é devido à sorte
    z_score = (sharpe_ratio - expected_max_sharpe) / std_adj if std_adj > 0 else 0
    p_value = 1 - stats.norm.cdf(z_score)
    
    # Confiança = 1 - p_value
    confidence = 1 - p_value
    
    # Passa se confiança >= nível desejado
    passed = confidence >= confidence_level
    
    return {
        'dsr': dsr,
        'p_value': p_value,
        'confidence': confidence,
        'passed': passed,
        'expected_max_sharpe': expected_max_sharpe,
        'adjusted_std': std_adj
    }


def calculate_dsr_from_returns(
    returns: np.ndarray,
    num_tests: int,
    confidence_level: float = 0.95
) -> Dict[str, Any]:
    """
    Calcula DSR diretamente a partir de retornos.
    
    Args:
        returns: Array de retornos da estratégia
        num_tests: Número de estratégias/testes realizados
        confidence_level: Nível de confiança desejado
        
    Returns:
        Dicionário com resultados do DSR
    """
    if len(returns) == 0:
        return {
            'dsr': -np.inf,
            'p_value': 1.0,
            'confidence': 0.0,
            'passed': False
        }
    
    # Calcula estatísticas dos retornos
    mean_return = np.mean(returns)
    std_return = np.std(returns)
    
    if std_return == 0:
        sharpe_ratio = 0.0
    else:
        # Sharpe Ratio anualizado (assumindo retornos diários)
        sharpe_ratio = mean_return / std_return * np.sqrt(252)
    
    # Calcula assimetria e curtose
    skewness = stats.skew(returns) if len(returns) > 2 else 0.0
    kurtosis = stats.kurtosis(returns, fisher=False) if len(returns) > 3 else 3.0
    
    return calculate_dsr(
        sharpe_ratio=sharpe_ratio,
        num_tests=num_tests,
        num_observations=len(returns),
        skewness=skewness,
        kurtosis=kurtosis,
        confidence_level=confidence_level
    )


def validate_strategy_with_dsr(
    sharpe_ratio: float,
    num_tests: int,
    num_observations: int,
    min_confidence: float = 0.95,
    min_sharpe: float = 0.5
) -> Dict[str, Any]:
    """
    Valida estratégia usando DSR com critérios mínimos.
    
    Args:
        sharpe_ratio: Sharpe Ratio observado
        num_tests: Número de testes realizados
        num_observations: Número de observações
        min_confidence: Confiança mínima requerida (padrão: 95%)
        min_sharpe: Sharpe mínimo requerido (padrão: 0.5)
        
    Returns:
        Dicionário com resultado da validação
    """
    dsr_result = calculate_dsr(
        sharpe_ratio=sharpe_ratio,
        num_tests=num_tests,
        num_observations=num_observations
    )
    
    # Garante que sharpe_ratio é escalar antes de usar
    if isinstance(sharpe_ratio, (list, np.ndarray)):
        sharpe_ratio = float(np.mean(sharpe_ratio)) if len(sharpe_ratio) > 0 else 0.0
    else:
        sharpe_ratio = float(sharpe_ratio)
    
    # Passa se:
    # 1. DSR > 0 (ajustado para sorte)
    # 2. Confiança >= mínimo
    # 3. Sharpe original >= mínimo
    # Garante que são escalares (não arrays)
    dsr_val = float(dsr_result['dsr']) if not isinstance(dsr_result['dsr'], (list, np.ndarray)) else float(np.mean(dsr_result['dsr']))
    conf_val = float(dsr_result['confidence']) if not isinstance(dsr_result['confidence'], (list, np.ndarray)) else float(np.mean(dsr_result['confidence']))
    sharpe_val = float(sharpe_ratio) if not isinstance(sharpe_ratio, (list, np.ndarray)) else float(np.mean(sharpe_ratio))
    
    passed = (
        dsr_val > 0 and
        conf_val >= min_confidence and
        sharpe_val >= min_sharpe
    )
    
    return {
        **dsr_result,
        'passed_validation': passed,
        'min_confidence': min_confidence,
        'min_sharpe': min_sharpe
    }
