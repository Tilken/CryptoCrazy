"""
Random Matrix Theory (RMT) - Limpeza de Matriz de Correlação

Implementação de RMT para filtrar ruído de matrizes de correlação de retornos,
seguindo o método descrito em "A Random Matrix Approach to Financial Cross-Correlations"
por Plerou et al. (2002).

Referência: Plerou, V., et al. (2002). A Random Matrix Approach to Financial Cross-Correlations.
"""

import numpy as np
from scipy.linalg import eigh
from typing import Tuple, Optional
import warnings


def calculate_correlation_matrix(returns: np.ndarray) -> np.ndarray:
    """
    Calcula matriz de correlação de retornos.
    
    Args:
        returns: Array 2D de shape (n_assets, n_periods) com retornos
        
    Returns:
        Matriz de correlação (n_assets, n_assets)
    """
    if returns.shape[0] == 0 or returns.shape[1] == 0:
        raise ValueError("Returns array deve ter pelo menos 1 ativo e 1 período")
    
    # Normaliza retornos (z-score)
    mean_returns = np.mean(returns, axis=1, keepdims=True)
    std_returns = np.std(returns, axis=1, keepdims=True)
    
    # Evita divisão por zero
    std_returns = np.where(std_returns == 0, 1.0, std_returns)
    
    normalized = (returns - mean_returns) / std_returns
    
    # Calcula correlação
    correlation = np.corrcoef(normalized)
    
    # Garante que é simétrica e tem diagonal = 1
    correlation = (correlation + correlation.T) / 2
    np.fill_diagonal(correlation, 1.0)
    
    return correlation


def marchenko_pastur_distribution(
    q: float,
    sigma: float = 1.0
) -> Tuple[float, float]:
    """
    Calcula limites da distribuição de Marchenko-Pastur.
    
    A distribuição de Marchenko-Pastur descreve os autovalores de uma matriz
    aleatória quando N, T → ∞ com razão q = N/T fixa.
    
    Args:
        q: Razão N/T (número de ativos / número de períodos)
        sigma: Variância (padrão: 1.0)
        
    Returns:
        Tupla (lambda_min, lambda_max) com limites da distribuição
    """
    if q <= 0:
        raise ValueError("q deve ser > 0")
    
    lambda_max = sigma ** 2 * (1 + np.sqrt(q)) ** 2
    lambda_min = sigma ** 2 * (1 - np.sqrt(q)) ** 2
    
    # lambda_min pode ser negativo se q > 1, nesse caso é 0
    lambda_min = max(0.0, lambda_min)
    
    return lambda_min, lambda_max


def filter_noise_eigenvalues(
    eigenvalues: np.ndarray,
    q: float,
    sigma: float = 1.0,
    confidence: float = 0.95
) -> np.ndarray:
    """
    Filtra autovalores que estão dentro da distribuição de ruído (Marchenko-Pastur).
    
    Args:
        eigenvalues: Array de autovalores
        q: Razão N/T
        sigma: Variância
        confidence: Nível de confiança (padrão: 95%)
        
    Returns:
        Array booleano: True para autovalores significativos (fora do ruído)
    """
    lambda_min, lambda_max = marchenko_pastur_distribution(q, sigma)
    
    # Ajusta lambda_max para nível de confiança
    # Usa aproximação: lambda_max_adj = lambda_max * (1 + alpha)
    # onde alpha aumenta com confidence
    alpha = (confidence - 0.5) * 2  # 0.0 para 50%, 1.0 para 100%
    lambda_max_adj = lambda_max * (1 + alpha * 0.1)  # Ajuste conservador
    
    # Autovalores significativos são maiores que lambda_max
    significant = eigenvalues > lambda_max_adj
    
    return significant


def clean_correlation_matrix_rmt(
    returns: np.ndarray,
    confidence: float = 0.95
) -> Tuple[np.ndarray, np.ndarray, dict]:
    """
    Limpa matriz de correlação usando Random Matrix Theory.
    
    Remove componentes de ruído da matriz de correlação, mantendo apenas
    correlações significativas (fora da distribuição de Marchenko-Pastur).
    
    Args:
        returns: Array 2D de shape (n_assets, n_periods) com retornos
        confidence: Nível de confiança para filtrar ruído (padrão: 0.95)
        
    Returns:
        Tupla (cleaned_correlation, original_correlation, stats):
        - cleaned_correlation: Matriz de correlação limpa
        - original_correlation: Matriz original
        - stats: Dicionário com estatísticas (eigenvalues, significant_count, etc.)
    """
    n_assets, n_periods = returns.shape
    
    if n_assets < 2:
        # Se há apenas 1 ativo, retorna matriz identidade
        corr = np.eye(1)
        return corr, corr, {
            'n_assets': n_assets,
            'n_periods': n_periods,
            'q': 0.0,
            'significant_eigenvalues': 0,
            'total_eigenvalues': 1
        }
    
    # Calcula razão q = N/T
    q = n_assets / n_periods if n_periods > 0 else 0.0
    
    # Calcula matriz de correlação original
    original_corr = calculate_correlation_matrix(returns)
    
    # Decomposição em autovalores e autovetores
    try:
        eigenvalues, eigenvectors = eigh(original_corr)
        # Ordena em ordem decrescente
        idx = np.argsort(eigenvalues)[::-1]
        eigenvalues = eigenvalues[idx]
        eigenvectors = eigenvectors[:, idx]
    except Exception as e:
        warnings.warn(f"Erro na decomposição: {e}. Retornando matriz original.")
        return original_corr, original_corr, {
            'n_assets': n_assets,
            'n_periods': n_periods,
            'q': q,
            'error': str(e)
        }
    
    # Filtra autovalores significativos (fora do ruído)
    significant = filter_noise_eigenvalues(eigenvalues, q, confidence=confidence)
    n_significant = np.sum(significant)
    
    # Reconstrói matriz usando apenas autovalores significativos
    # Mantém pelo menos o maior autovalor (sempre significativo)
    if n_significant == 0:
        # Se nenhum é significativo, mantém apenas o maior
        significant[0] = True
        n_significant = 1
    
    # Reconstrói: C = V * Lambda * V^T
    # Onde Lambda contém apenas autovalores significativos
    lambda_clean = np.zeros_like(eigenvalues)
    lambda_clean[significant] = eigenvalues[significant]
    
    # Reconstrói matriz
    cleaned_corr = eigenvectors @ np.diag(lambda_clean) @ eigenvectors.T
    
    # Garante simetria e diagonal = 1
    cleaned_corr = (cleaned_corr + cleaned_corr.T) / 2
    np.fill_diagonal(cleaned_corr, 1.0)
    
    # Garante que é positiva semi-definida (corrige pequenos erros numéricos)
    # Adiciona pequeno valor à diagonal se necessário
    min_eigenval = np.min(np.linalg.eigvalsh(cleaned_corr))
    if min_eigenval < -1e-10:
        cleaned_corr += np.eye(n_assets) * abs(min_eigenval) * 1.1
    
    stats = {
        'n_assets': n_assets,
        'n_periods': n_periods,
        'q': q,
        'significant_eigenvalues': n_significant,
        'total_eigenvalues': len(eigenvalues),
        'max_eigenvalue': float(np.max(eigenvalues)),
        'min_eigenvalue': float(np.min(eigenvalues)),
        'lambda_max_theoretical': marchenko_pastur_distribution(q)[1] if q > 0 else 0.0
    }
    
    return cleaned_corr, original_corr, stats


def calculate_distance_matrix(correlation: np.ndarray) -> np.ndarray:
    """
    Calcula matriz de distância a partir de matriz de correlação.
    
    Usa distância métrica: d_ij = sqrt(2 * (1 - r_ij))
    onde r_ij é a correlação entre ativos i e j.
    
    Args:
        correlation: Matriz de correlação (n_assets, n_assets)
        
    Returns:
        Matriz de distância (n_assets, n_assets)
    """
    # Garante que correlações estão em [-1, 1]
    correlation = np.clip(correlation, -1.0, 1.0)
    
    # Calcula distância: d = sqrt(2 * (1 - r))
    distance = np.sqrt(2 * (1 - correlation))
    
    # Garante que diagonal é 0
    np.fill_diagonal(distance, 0.0)
    
    return distance
