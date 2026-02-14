"""
Hierarchical Risk Parity (HRP) - Alocação de Capital

Implementação do método HRP conforme descrito em "Building Diversified Portfolios
that Outperform Out of Sample" por Marcos Lopez de Prado (2016).

HRP é superior a métodos tradicionais (Markowitz, Risk Parity) porque:
1. Não requer inversão de matriz de covariância (estável numericamente)
2. Funciona mesmo com correlações altas
3. Produz alocações mais robustas out-of-sample

Referência: Lopez de Prado, M. (2016). Building Diversified Portfolios that Outperform Out of Sample.
"""

import numpy as np
from scipy.cluster.hierarchy import linkage, dendrogram, fcluster
from scipy.spatial.distance import squareform
from typing import Tuple, Optional, Dict, Any
import warnings

from .rmt import clean_correlation_matrix_rmt, calculate_distance_matrix


def compute_linkage_matrix(
    distance_matrix: np.ndarray,
    method: str = 'ward'
) -> np.ndarray:
    """
    Calcula matriz de linkage para clustering hierárquico.
    
    Args:
        distance_matrix: Matriz de distância (n_assets, n_assets)
        method: Método de linkage ('ward', 'complete', 'average', 'single')
        
    Returns:
        Matriz de linkage (formato scipy.cluster.hierarchy)
    """
    # Converte para formato condensado (necessário para linkage)
    condensed_dist = squareform(distance_matrix, checks=False)
    
    # Calcula linkage
    linkage_matrix = linkage(condensed_dist, method=method)
    
    return linkage_matrix


def compute_quasi_diagonal_matrix(
    linkage_matrix: np.ndarray,
    n_assets: int
) -> np.ndarray:
    """
    Reordena matriz de correlação para forma quasi-diagonal baseada no dendrograma.
    
    Args:
        linkage_matrix: Matriz de linkage do clustering
        n_assets: Número de ativos
        
    Returns:
        Array com índices reordenados
    """
    # Converte linkage para formato de árvore
    # Usa fcluster para obter clusters e depois reordena
    # Método alternativo: percorre dendrograma manualmente
    
    # Obtém ordem dos índices do dendrograma
    # Usa método recursivo para percorrer árvore
    def get_dendrogram_order(linkage_matrix, n):
        """Obtém ordem dos índices do dendrograma."""
        if n <= 1:
            return [0]
        
        # Última fusão (linkage[-1])
        last_merge = linkage_matrix[-1]
        left = int(last_merge[0])
        right = int(last_merge[1])
        
        # Recursivamente obtém ordem de cada sub-árvore
        if left < n:
            left_order = [left]
        else:
            left_order = get_dendrogram_order(linkage_matrix[:left-n+1], left)
        
        if right < n:
            right_order = [right]
        else:
            right_order = get_dendrogram_order(linkage_matrix[:right-n+1], right)
        
        return left_order + right_order
    
    try:
        order = get_dendrogram_order(linkage_matrix, n_assets)
    except:
        # Fallback: ordem original
        order = list(range(n_assets))
    
    return np.array(order)


def compute_recursive_bisection(
    covariance: np.ndarray,
    linkage_matrix: np.ndarray,
    n_assets: int
) -> np.ndarray:
    """
    Calcula pesos usando bissecção recursiva baseada no dendrograma.
    
    Este é o coração do algoritmo HRP. Aloca capital de forma inversamente
    proporcional à variância de cada cluster.
    
    Args:
        covariance: Matriz de covariância (n_assets, n_assets)
        linkage_matrix: Matriz de linkage
        n_assets: Número de ativos
        
    Returns:
        Array de pesos (n_assets,)
    """
    # Inicializa pesos
    weights = np.ones(n_assets) / n_assets
    
    # Lista de clusters ativos (inicialmente cada ativo é um cluster)
    clusters = [set([i]) for i in range(n_assets)]
    
    # Processa cada fusão do dendrograma (de baixo para cima)
    for i in range(len(linkage_matrix)):
        left_idx = int(linkage_matrix[i, 0])
        right_idx = int(linkage_matrix[i, 1])
        
        # Encontra clusters correspondentes
        left_cluster = None
        right_cluster = None
        
        for j, cluster in enumerate(clusters):
            if left_idx in cluster or (left_idx >= n_assets and 
                any(left_idx - n_assets == k for k in range(len(clusters)) if k < len(clusters))):
                left_cluster = j
            if right_idx in cluster or (right_idx >= n_assets and 
                any(right_idx - n_assets == k for k in range(len(clusters)) if k < len(clusters))):
                right_cluster = j
        
        if left_cluster is None or right_cluster is None:
            continue
        
        if left_cluster == right_cluster:
            continue
        
        # Calcula variância de cada cluster
        left_var = _compute_cluster_variance(clusters[left_cluster], covariance)
        right_var = _compute_cluster_variance(clusters[right_cluster], covariance)
        
        # Calcula alfa (peso para cada cluster)
        total_var = left_var + right_var
        if total_var > 0:
            alpha_left = right_var / total_var
            alpha_right = left_var / total_var
        else:
            alpha_left = 0.5
            alpha_right = 0.5
        
        # Redistribui pesos dentro de cada cluster
        left_weight_sum = sum(weights[j] for j in clusters[left_cluster])
        right_weight_sum = sum(weights[j] for j in clusters[right_cluster])
        
        for j in clusters[left_cluster]:
            weights[j] = alpha_left * weights[j] / left_weight_sum if left_weight_sum > 0 else 0
        
        for j in clusters[right_cluster]:
            weights[j] = alpha_right * weights[j] / right_weight_sum if right_weight_sum > 0 else 0
        
        # Mescla clusters
        clusters[left_cluster].update(clusters[right_cluster])
        clusters.pop(right_cluster)
    
    # Normaliza pesos
    total_weight = np.sum(weights)
    if total_weight > 0:
        weights = weights / total_weight
    else:
        weights = np.ones(n_assets) / n_assets
    
    return weights


def _compute_cluster_variance(cluster: set, covariance: np.ndarray) -> float:
    """
    Calcula variância de um cluster de ativos.
    
    Args:
        cluster: Set de índices de ativos no cluster
        covariance: Matriz de covariância
        
    Returns:
        Variância do cluster
    """
    if len(cluster) == 0:
        return 0.0
    
    cluster_list = list(cluster)
    cluster_cov = covariance[np.ix_(cluster_list, cluster_list)]
    
    # Variância do cluster = traço da matriz de covariância
    variance = np.trace(cluster_cov)
    
    return variance


def optimize_portfolio_hrp(
    returns: np.ndarray,
    use_rmt: bool = True,
    rmt_confidence: float = 0.95,
    linkage_method: str = 'ward'
) -> Dict[str, Any]:
    """
    Otimiza portfólio usando Hierarchical Risk Parity (HRP).
    
    Args:
        returns: Array 2D de shape (n_assets, n_periods) com retornos
        use_rmt: Se True, usa RMT para limpar matriz de correlação
        rmt_confidence: Nível de confiança para RMT (padrão: 0.95)
        linkage_method: Método de linkage ('ward', 'complete', 'average')
        
    Returns:
        Dicionário com:
        - weights: Pesos do portfólio (n_assets,)
        - covariance: Matriz de covariância usada
        - correlation: Matriz de correlação (limpa se use_rmt=True)
        - distance: Matriz de distância
        - linkage_matrix: Matriz de linkage
        - stats: Estatísticas (variância, sharpe, etc.)
    """
    n_assets, n_periods = returns.shape
    
    if n_assets == 0:
        raise ValueError("Deve haver pelo menos 1 ativo")
    
    if n_assets == 1:
        # Caso trivial: 100% em um único ativo
        return {
            'weights': np.array([1.0]),
            'covariance': np.array([[np.var(returns[0])]]),
            'correlation': np.array([[1.0]]),
            'distance': np.array([[0.0]]),
            'linkage_matrix': np.array([]),
            'stats': {
                'portfolio_variance': float(np.var(returns[0])),
                'portfolio_std': float(np.std(returns[0])),
                'n_assets': 1
            }
        }
    
    # Calcula retornos médios e covariância
    mean_returns = np.mean(returns, axis=1)
    covariance = np.cov(returns)
    
    # Limpa matriz de correlação usando RMT se solicitado
    if use_rmt:
        correlation, original_corr, rmt_stats = clean_correlation_matrix_rmt(
            returns, confidence=rmt_confidence
        )
        
        # Reconstrói covariância a partir da correlação limpa
        # C = D * R * D, onde D é matriz diagonal com desvios padrão
        std_devs = np.sqrt(np.diag(covariance))
        std_matrix = np.outer(std_devs, std_devs)
        covariance = correlation * std_matrix
    else:
        correlation = np.corrcoef(returns)
        rmt_stats = {}
    
    # Calcula matriz de distância
    distance = calculate_distance_matrix(correlation)
    
    # Computa linkage hierárquico
    linkage_matrix = compute_linkage_matrix(distance, method=linkage_method)
    
    # Computa pesos usando bissecção recursiva
    weights = compute_recursive_bisection(covariance, linkage_matrix, n_assets)
    
    # Calcula estatísticas do portfólio
    portfolio_variance = weights @ covariance @ weights
    portfolio_std = np.sqrt(portfolio_variance)
    portfolio_return = weights @ mean_returns
    
    # Sharpe Ratio (assumindo risk-free = 0)
    sharpe_ratio = portfolio_return / portfolio_std if portfolio_std > 0 else 0.0
    
    stats = {
        'portfolio_variance': float(portfolio_variance),
        'portfolio_std': float(portfolio_std),
        'portfolio_return': float(portfolio_return),
        'sharpe_ratio': float(sharpe_ratio),
        'n_assets': n_assets,
        'n_periods': n_periods,
        'rmt_stats': rmt_stats if use_rmt else None
    }
    
    return {
        'weights': weights,
        'covariance': covariance,
        'correlation': correlation,
        'distance': distance,
        'linkage_matrix': linkage_matrix,
        'stats': stats
    }
