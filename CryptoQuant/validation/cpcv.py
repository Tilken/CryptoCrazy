"""
Combinatorial Purged Cross-Validation (CPCV)

Implementação do método CPCV conforme descrito em "Advances in Financial Machine Learning"
por Marcos Lopez de Prado. Este método é superior ao Walk-Forward tradicional porque:

1. Não descarta dados valiosos
2. Gera múltiplos caminhos de teste independentes
3. Aplica purging e embargo para evitar look-ahead bias
4. Produz distribuição de resultados, não apenas um único valor

Referência: Lopez de Prado, M. (2018). Advances in Financial Machine Learning.
"""

import numpy as np
from typing import List, Tuple, Dict, Callable, Any
from itertools import combinations
import pandas as pd
from datetime import timedelta


def to_scalar(val):
    """
    Converte qualquer tipo de array/numpy para float Python puro.
    Blindagem agressiva contra arrays numpy que causam 'ambiguous truth value'.
    """
    if val is None:
        return 0.0
    
    if isinstance(val, (np.ndarray, np.generic)):
        try:
            return float(val.item())
        except (ValueError, AttributeError):
            try:
                if val.size == 0:
                    return 0.0
                return float(np.nanmean(val))
            except:
                return 0.0
    
    if hasattr(val, 'item'):
        try:
            return float(val.item())
        except (ValueError, AttributeError, TypeError):
            try:
                if hasattr(val, 'iloc'):
                    return float(val.iloc[0]) if len(val) > 0 else 0.0
                elif hasattr(val, '__len__') and len(val) > 0:
                    return float(val[0])
                else:
                    return 0.0
            except:
                return 0.0
    
    if isinstance(val, (list, tuple)):
        if len(val) == 0:
            return 0.0
        try:
            return float(val[0]) if not np.isnan(val[0]) else 0.0
        except:
            return 0.0
    
    if isinstance(val, (int, float)):
        try:
            result = float(val)
            return result if not np.isnan(result) else 0.0
        except:
            return 0.0
    
    try:
        result = float(val)
        return result if not np.isnan(result) else 0.0
    except (ValueError, TypeError, AttributeError):
        return 0.0


def generate_cpcv_splits(
    n_samples: int,
    n_groups: int = 6,
    test_size: int = 2,
    purge_pct: float = 0.01,
    embargo_pct: float = 0.01
) -> List[Tuple[np.ndarray, np.ndarray]]:
    """
    Gera todas as combinações possíveis de splits para CPCV.
    
    Args:
        n_samples: Número total de amostras (barras de tempo)
        n_groups: Número de grupos para dividir os dados (padrão: 6)
        test_size: Número de grupos para usar como teste (padrão: 2)
        purge_pct: Percentual de dados para purgar antes do teste (padrão: 1%)
        embargo_pct: Percentual de dados para embargo após o teste (padrão: 1%)
        
    Returns:
        Lista de tuplas (train_indices, test_indices) para cada combinação
    """
    # Divide os dados em grupos aproximadamente iguais
    group_size = n_samples // n_groups
    groups = []
    
    for i in range(n_groups):
        start_idx = i * group_size
        if i == n_groups - 1:
            # Último grupo pega o restante
            end_idx = n_samples
        else:
            end_idx = (i + 1) * group_size
        groups.append((start_idx, end_idx))
    
    # Gera todas as combinações de grupos de teste
    test_group_combinations = list(combinations(range(n_groups), test_size))
    
    splits = []
    purge_size = int(n_samples * purge_pct)
    embargo_size = int(n_samples * embargo_pct)
    
    for test_groups in test_group_combinations:
        # Índices de teste: todos os grupos de teste combinados
        test_indices = []
        for group_idx in test_groups:
            start, end = groups[group_idx]
            test_indices.extend(range(start, end))
        test_indices = np.array(sorted(test_indices))
        
        # Índices de treino: todos os outros grupos, menos purging e embargo
        train_indices = []
        for i in range(n_groups):
            if i not in test_groups:
                start, end = groups[i]
                # Aplica purging: remove dados próximos ao início do teste
                if test_indices[0] - purge_size > start:
                    start = max(start, test_indices[0] - purge_size)
                # Aplica embargo: remove dados próximos ao fim do teste
                if test_indices[-1] + embargo_size < end:
                    end = min(end, test_indices[-1] + embargo_size)
                train_indices.extend(range(start, end))
        
        train_indices = np.array(sorted(train_indices))
        
        # Garante que há dados suficientes
        if len(train_indices) > 0 and len(test_indices) > 0:
            splits.append((train_indices, test_indices))
    
    return splits


def run_cpcv_validation(
    strategy_func: Callable,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    timestamps: np.ndarray = None,
    fees: float = 0.001,
    n_groups: int = 6,
    test_size: int = 2,
    min_trades_per_week: float = 1.0,
    apply_physics_filters: bool = True
) -> Dict[str, Any]:
    """
    Executa validação CPCV completa em uma estratégia.
    
    Args:
        strategy_func: Função compilada da estratégia GP
        data: Dicionário com dados de mercado e indicadores
        prices: Array de preços (close)
        timestamps: Array de timestamps (opcional, para calcular trades por semana)
        fees: Taxa de comissão
        n_groups: Número de grupos para CPCV
        test_size: Número de grupos para teste
        min_trades_per_week: Mínimo de trades por semana (requisito do usuário)
        apply_physics_filters: Se True, aplica filtros de física
        
    Returns:
        Dicionário com resultados da validação:
        - sharpe_ratios: Lista de Sharpe Ratios de cada split
        - mean_sharpe: Sharpe médio
        - std_sharpe: Desvio padrão do Sharpe
        - min_sharpe: Sharpe mínimo (cauda inferior)
        - passed: Se a estratégia passou na validação
        - num_splits: Número de splits válidos
        - trades_per_week: Trades por semana médio
    """
    from CryptoQuant.simulation.fast_backtester import fast_backtest
    from CryptoQuant.physics_lab import calculate_hurst_exponent, classify_market_regime
    from CryptoQuant.physics_lab import calculate_shannon_entropy
    
    n_samples = len(prices)
    
    # Gera splits CPCV
    splits = generate_cpcv_splits(n_samples, n_groups, test_size)
    
    sharpe_ratios = []
    num_trades_list = []
    total_weeks = 0
    
    for train_idx, test_idx in splits:
        try:
            # Prepara dados de teste
            test_data = {}
            for key, values in data.items():
                test_data[key] = values[test_idx]
            test_prices = prices[test_idx]
            
            # Gera sinais
            entries = strategy_func(test_data)
            
            # Garante tamanho correto
            if len(entries) != len(test_prices):
                entries = np.resize(entries, len(test_prices))
            entries = entries.astype(bool)
            
            # Aplica filtros de física
            if apply_physics_filters:
                if 'hurst' not in test_data:
                    hurst = calculate_hurst_exponent(test_prices, method="R/S")
                    regime = classify_market_regime(hurst)
                    if regime == "random_walk":
                        continue  # Pula este split
                
                if 'entropy' not in test_data:
                    entropy = calculate_shannon_entropy(
                        test_prices, 
                        window=min(252, len(test_prices)//2)
                    )
                    entropy = np.asarray(entropy)
                    low_entropy_mask = np.zeros(len(test_prices), dtype=bool)
                    if len(entropy) >= len(test_prices):
                        low_entropy_mask[:] = entropy[-len(test_prices):] < 0.3
                    else:
                        low_entropy_mask[-len(entropy):] = entropy < 0.3
                    if np.any(low_entropy_mask):
                        entries = entries & ~low_entropy_mask
            
            # Cria sinais de saída (holding period adaptativo)
            signal_ratio = np.sum(entries) / len(test_prices) if len(test_prices) > 0 else 0
            holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
            exits = np.roll(entries, holding)
            exits[:holding] = False
            
            # Executa backtest usando fast_backtest (muito mais rápido!)
            fast_metrics = fast_backtest(test_prices, entries, exits, fees=fees)
            metrics = {
                'sharpe_ratio': fast_metrics.sharpe_ratio,
                'num_trades': fast_metrics.num_trades,
                'total_return': fast_metrics.total_return
            }
            
            # Calcula trades por semana se timestamps disponíveis
            if timestamps is not None and len(test_idx) > 0:
                test_timestamps = timestamps[test_idx]
                if len(test_timestamps) > 1:
                    # Calcula duração em semanas
                    start_time = pd.to_datetime(test_timestamps[0])
                    end_time = pd.to_datetime(test_timestamps[-1])
                    duration_weeks = (end_time - start_time).total_seconds() / (7 * 24 * 3600)
                    if duration_weeks > 0:
                        # Garante que num_trades é escalar
                        num_trades = int(to_scalar(metrics['num_trades']))
                        trades_per_week = num_trades / duration_weeks
                        total_weeks += duration_weeks
                    else:
                        trades_per_week = 0.0
                else:
                    trades_per_week = 0.0
            else:
                # Estimativa: assume dados diários
                duration_weeks = len(test_idx) / 7.0
                if duration_weeks > 0:
                    num_trades = int(to_scalar(metrics['num_trades']))
                    trades_per_week = num_trades / duration_weeks
                else:
                    trades_per_week = 0.0
                total_weeks += duration_weeks
            
            # Verifica mínimo de trades por semana
            if trades_per_week < min_trades_per_week:
                continue  # Pula este split se não atende requisito
            
            # Garante que sharpe é escalar antes de usar
            sharpe = to_scalar(metrics['sharpe_ratio'])
            if not np.isnan(sharpe):
                sharpe_ratios.append(sharpe)
                num_trades_list.append(int(to_scalar(metrics['num_trades'])))
                
        except Exception:
            # Em caso de erro, pula este split
            continue
    
    # Calcula estatísticas
    if len(sharpe_ratios) == 0:
        return {
            'sharpe_ratios': [],
            'mean_sharpe': -np.inf,
            'std_sharpe': 0.0,
            'min_sharpe': -np.inf,
            'passed': False,
            'num_splits': 0,
            'trades_per_week': 0.0,
            'num_trades_list': []
        }
    
    sharpe_array = np.array(sharpe_ratios)
    mean_sharpe = np.mean(sharpe_array)
    std_sharpe = np.std(sharpe_array)
    min_sharpe = np.min(sharpe_array)
    
    # Calcula trades por semana médio
    # Soma todos os trades e divide pelo total de semanas
    if total_weeks > 0 and len(num_trades_list) > 0:
        total_trades = sum(num_trades_list)
        avg_trades_per_week = total_trades / total_weeks
    else:
        avg_trades_per_week = 0.0
    
    # Estratégia passa se:
    # 1. Tem pelo menos 3 splits válidos
    # 2. Sharpe médio > 0
    # 3. Cauda inferior (min_sharpe) > -0.5 (não é catastrófico)
    # Garante que são escalares (não arrays)
    mean_sharpe_scalar = float(mean_sharpe) if not isinstance(mean_sharpe, (list, np.ndarray)) else float(np.mean(mean_sharpe))
    min_sharpe_scalar = float(min_sharpe) if not isinstance(min_sharpe, (list, np.ndarray)) else float(np.min(min_sharpe))
    
    passed = (
        len(sharpe_ratios) >= 3 and
        mean_sharpe_scalar > 0.0 and
        min_sharpe_scalar > -0.5
    )
    
    return {
        'sharpe_ratios': sharpe_ratios,
        'mean_sharpe': mean_sharpe,
        'std_sharpe': std_sharpe,
        'min_sharpe': min_sharpe,
        'passed': passed,
        'num_splits': len(sharpe_ratios),
        'trades_per_week': avg_trades_per_week,
        'num_trades_list': num_trades_list
    }
