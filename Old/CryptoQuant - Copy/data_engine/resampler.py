"""
Multi-Timeframe Resampler - Converte dados para diferentes timeframes

Permite testar estratégias em múltiplos timeframes sem precisar
fazer múltiplas chamadas à API.
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Tuple, Optional
from datetime import datetime, timedelta


def resample_ohlcv(
    data: Dict[str, np.ndarray],
    timestamps: np.ndarray,
    source_tf: str,
    target_tf: str
) -> Tuple[Dict[str, np.ndarray], np.ndarray]:
    """
    Resamplea dados OHLCV de um timeframe para outro.
    
    Args:
        data: Dict com 'open', 'high', 'low', 'close', 'volume'
        timestamps: Array de timestamps
        source_tf: Timeframe de origem (ex: '1h', '15m')
        target_tf: Timeframe de destino (ex: '4h', '1d')
        
    Returns:
        (data_resampled, timestamps_resampled)
    """
    # Converte timeframes para minutos
    source_minutes = _tf_to_minutes(source_tf)
    target_minutes = _tf_to_minutes(target_tf)
    
    if target_minutes <= source_minutes:
        # Não pode resamplear para timeframe menor ou igual
        return data, timestamps
    
    # Fator de agregação
    factor = target_minutes // source_minutes
    
    # Número de candles no novo timeframe
    n_candles = len(timestamps) // factor
    
    if n_candles == 0:
        return data, timestamps
    
    # Trunca para múltiplo do fator
    truncated_len = n_candles * factor
    
    # Resamplea cada campo
    open_vals = data.get('open', np.array([]))[:truncated_len]
    high_vals = data.get('high', np.array([]))[:truncated_len]
    low_vals = data.get('low', np.array([]))[:truncated_len]
    close_vals = data.get('close', np.array([]))[:truncated_len]
    volume_vals = data.get('volume', np.array([]))[:truncated_len]
    ts_vals = timestamps[:truncated_len]
    
    # Reshape para agregação
    open_reshaped = open_vals.reshape(n_candles, factor)
    high_reshaped = high_vals.reshape(n_candles, factor)
    low_reshaped = low_vals.reshape(n_candles, factor)
    close_reshaped = close_vals.reshape(n_candles, factor)
    volume_reshaped = volume_vals.reshape(n_candles, factor)
    ts_reshaped = ts_vals.reshape(n_candles, factor)
    
    # Agrega: open = primeiro, high = max, low = min, close = último, volume = soma
    resampled_data = {
        'open': open_reshaped[:, 0],  # Primeiro valor
        'high': np.max(high_reshaped, axis=1),  # Máximo
        'low': np.min(low_reshaped, axis=1),  # Mínimo
        'close': close_reshaped[:, -1],  # Último valor
        'volume': np.sum(volume_reshaped, axis=1),  # Soma
    }
    
    # Timestamp é o primeiro de cada grupo
    resampled_timestamps = ts_reshaped[:, 0]
    
    return resampled_data, resampled_timestamps


def _tf_to_minutes(tf: str) -> int:
    """Converte string de timeframe para minutos."""
    tf = tf.lower().strip()
    
    if tf.endswith('m'):
        return int(tf[:-1])
    elif tf.endswith('h'):
        return int(tf[:-1]) * 60
    elif tf.endswith('d'):
        return int(tf[:-1]) * 60 * 24
    elif tf.endswith('w'):
        return int(tf[:-1]) * 60 * 24 * 7
    else:
        # Tenta parsear como minutos
        try:
            return int(tf)
        except ValueError:
            return 60  # Default: 1 hora


def generate_multi_timeframe_data(
    data: Dict[str, np.ndarray],
    timestamps: np.ndarray,
    source_tf: str = '1h',
    target_tfs: List[str] = None
) -> Dict[str, Tuple[Dict[str, np.ndarray], np.ndarray]]:
    """
    Gera dados para múltiplos timeframes a partir de um timeframe base.
    
    Args:
        data: Dados OHLCV originais
        timestamps: Timestamps originais
        source_tf: Timeframe dos dados originais
        target_tfs: Lista de timeframes para gerar (ex: ['2h', '4h', '1d'])
        
    Returns:
        Dict com chave = timeframe, valor = (data, timestamps)
    """
    if target_tfs is None:
        target_tfs = ['2h', '4h', '6h', '12h', '1d']
    
    result = {
        source_tf: (data, timestamps)  # Inclui o original
    }
    
    for tf in target_tfs:
        try:
            tf_data, tf_timestamps = resample_ohlcv(data, timestamps, source_tf, tf)
            if len(tf_timestamps) > 50:  # Pelo menos 50 candles
                result[tf] = (tf_data, tf_timestamps)
        except Exception as e:
            print(f"Erro ao resamplear para {tf}: {e}")
            continue
    
    return result


def get_available_target_timeframes(source_tf: str) -> List[str]:
    """
    Retorna lista de timeframes possíveis para resamplear a partir do source.
    
    Args:
        source_tf: Timeframe de origem
        
    Returns:
        Lista de timeframes disponíveis para conversão
    """
    source_minutes = _tf_to_minutes(source_tf)
    
    # Timeframes padrão
    all_tfs = ['1m', '5m', '15m', '30m', '1h', '2h', '3h', '4h', '6h', '8h', '12h', '1d', '3d', '1w']
    
    available = []
    for tf in all_tfs:
        tf_minutes = _tf_to_minutes(tf)
        if tf_minutes > source_minutes and tf_minutes % source_minutes == 0:
            available.append(tf)
    
    return available


class MultiTimeframeValidator:
    """
    Validador que testa estratégias em múltiplos timeframes.
    
    Uma estratégia só é aprovada se passar em todos os timeframes configurados.
    """
    
    def __init__(
        self,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: np.ndarray,
        source_tf: str = '1h',
        target_tfs: List[str] = None,
        min_sharpe_per_tf: float = 0.3,
        require_all_positive: bool = True
    ):
        """
        Inicializa validador multi-timeframe.
        
        Args:
            data: Dados OHLCV originais
            prices: Array de preços (close)
            timestamps: Timestamps
            source_tf: Timeframe original
            target_tfs: Timeframes para testar
            min_sharpe_per_tf: Sharpe mínimo em cada timeframe
            require_all_positive: Se True, exige Sharpe > 0 em todos os TFs
        """
        self.source_tf = source_tf
        self.min_sharpe_per_tf = min_sharpe_per_tf
        self.require_all_positive = require_all_positive
        
        # Gera dados multi-timeframe
        if target_tfs is None:
            target_tfs = get_available_target_timeframes(source_tf)[:4]  # Max 4 TFs
        
        self.timeframe_data = generate_multi_timeframe_data(
            data, timestamps, source_tf, target_tfs
        )
        
        self.timeframes = list(self.timeframe_data.keys())
    
    def validate(self, strategy_func, fees: float = 0.001) -> Tuple[bool, Dict[str, float]]:
        """
        Valida estratégia em todos os timeframes.
        
        Args:
            strategy_func: Função compilada da estratégia
            fees: Taxa de transação
            
        Returns:
            (passou, dict_sharpe_por_timeframe)
        """
        from CryptoQuant.simulation.fast_backtester import fast_backtest
        
        results = {}
        all_positive = True
        all_above_min = True
        
        for tf, (tf_data, tf_timestamps) in self.timeframe_data.items():
            try:
                # Gera sinais
                entries = strategy_func(tf_data)
                prices = tf_data.get('close', np.array([]))
                
                if len(entries) != len(prices):
                    entries = np.resize(entries, len(prices))
                entries = entries.astype(bool)
                
                # Exits (holding adaptativo)
                signal_ratio = np.sum(entries) / len(prices) if len(prices) > 0 else 0
                holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
                exits = np.roll(entries, holding)
                exits[:holding] = False
                
                # Backtest usando fast_backtest
                metrics = fast_backtest(prices, entries, exits, fees=fees)
                
                sharpe = float(metrics.sharpe_ratio)
                results[tf] = sharpe
                
                if sharpe <= 0:
                    all_positive = False
                if sharpe < self.min_sharpe_per_tf:
                    all_above_min = False
                    
            except Exception as e:
                results[tf] = -999.0
                all_positive = False
                all_above_min = False
        
        # Determina se passou
        if self.require_all_positive:
            passed = all_positive and all_above_min
        else:
            passed = all_above_min
        
        return passed, results
    
    def get_fitness_multi_tf(self, strategy_func, fees: float = 0.001) -> float:
        """
        Calcula fitness agregado considerando todos os timeframes.
        
        Usa média geométrica dos Sharpe Ratios (penaliza inconsistência).
        
        Args:
            strategy_func: Função da estratégia
            fees: Taxa de transação
            
        Returns:
            Fitness agregado
        """
        passed, results = self.validate(strategy_func, fees)
        
        sharpes = list(results.values())
        
        if not sharpes:
            return -100.0
        
        # Remove valores muito negativos
        sharpes = [max(s, -10) for s in sharpes]
        
        # Se algum é muito negativo, penaliza
        if any(s < -1 for s in sharpes):
            return min(sharpes) * 2  # Penaliza muito
        
        # Média geométrica (requer todos positivos)
        if all(s > 0 for s in sharpes):
            # Média geométrica
            product = 1.0
            for s in sharpes:
                product *= s
            geometric_mean = product ** (1 / len(sharpes))
            return geometric_mean
        else:
            # Média aritmética penalizada
            avg = sum(sharpes) / len(sharpes)
            n_negative = sum(1 for s in sharpes if s <= 0)
            penalty = 1.0 - (n_negative / len(sharpes)) * 0.5
            return avg * penalty
