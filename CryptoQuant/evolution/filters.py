"""
Filter Chain - Cadeia de Filtros para Estratégias

Documenta e aplica todos os filtros do sistema Quant Factory.
"""

import numpy as np
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from enum import Enum

from CryptoQuant.physics_lab import (
    calculate_hurst_exponent,
    calculate_shannon_entropy,
    classify_market_regime,
    is_strategy_compatible
)
from CryptoQuant.simulation.fast_backtester import fast_backtest
from CryptoQuant.validation import validate_strategy


def to_scalar(val):
    """
    Converte qualquer tipo de array/numpy para float Python puro.
    Blindagem agressiva contra arrays numpy que causam 'ambiguous truth value'.
    """
    # Se for None, retorna 0.0
    if val is None:
        return 0.0
    
    # Se for array numpy ou tipo numpy genérico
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
    
    # Se for Series do Polars ou Pandas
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
    
    # Se for lista ou tupla
    if isinstance(val, (list, tuple)):
        if len(val) == 0:
            return 0.0
        try:
            return float(val[0]) if not np.isnan(val[0]) else 0.0
        except:
            return 0.0
    
    # Se já for int ou float
    if isinstance(val, (int, float)):
        try:
            result = float(val)
            return result if not np.isnan(result) else 0.0
        except:
            return 0.0
    
    # Fallback final
    try:
        result = float(val)
        return result if not np.isnan(result) else 0.0
    except (ValueError, TypeError, AttributeError):
        return 0.0


class FilterType(Enum):
    """Tipos de filtros disponíveis."""
    PHYSICS_HURST = "physics_hurst"
    PHYSICS_ENTROPY = "physics_entropy"
    MIN_TRADES = "min_trades"
    MIN_TRADES_PER_WEEK = "min_trades_per_week"
    MIN_SHARPE = "min_sharpe"
    MAX_DRAWDOWN = "max_drawdown"
    MIN_WIN_RATE = "min_win_rate"
    CPCV_VALIDATION = "cpcv_validation"
    DSR_VALIDATION = "dsr_validation"
    FULL_VALIDATION = "full_validation"
    DATA_QUALITY_CHECK = "data_quality_check"


@dataclass
class FilterResult:
    """Resultado de um filtro."""
    passed: bool
    filter_type: FilterType
    message: str
    details: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.details is None:
            self.details = {}


class FilterChain:
    """
    Cadeia de filtros para validação de estratégias.
    
    Aplica múltiplos filtros sequencialmente e retorna resultado consolidado.
    """
    
    def __init__(self):
        """Inicializa cadeia de filtros."""
        self.filters: List[FilterType] = []
        self.config: Dict[str, Any] = {}
    
    def add_filter(self, filter_type: FilterType, config: Optional[Dict[str, Any]] = None):
        """
        Adiciona um filtro à cadeia.
        
        Args:
            filter_type: Tipo de filtro
            config: Configuração do filtro (opcional)
        """
        self.filters.append(filter_type)
        if config:
            self.config[filter_type.value] = config

    def _param(self, filter_key: str, param_name: str, default: Any):
        """Extrai parâmetro escalar da config do filtro. Config é armazenada por filter_type.value como dict."""
        cfg = self.config.get(filter_key, default)
        if isinstance(cfg, dict):
            return cfg.get(param_name, default)
        if isinstance(cfg, (int, float)):
            return cfg
        return default
    
    def apply(
        self,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray] = None
    ) -> List[FilterResult]:
        """
        Aplica todos os filtros da cadeia.
        
        Args:
            strategy_func: Função compilada da estratégia
            data: Dados de mercado
            prices: Preços (close)
            timestamps: Timestamps (opcional)
            
        Returns:
            Lista de resultados de filtros
        """
        results = []
        
        for filter_type in self.filters:
            try:
                result = self._apply_single_filter(
                    filter_type, strategy_func, data, prices, timestamps
                )
            except Exception as e:
                # Nunca propagar exceção: registrar falha específica do filtro para eliminar "unknown_filter"
                result = FilterResult(
                    passed=False,
                    filter_type=filter_type,
                    message=f"Exception during filter execution: {type(e).__name__}: {e}",
                    details={
                        "exception_type": type(e).__name__,
                        "exception": str(e),
                    },
                )
            results.append(result)
            
            # Se filtro falhou, pode parar aqui (dependendo da configuração)
            # Garante bool Python (evita numpy.bool_ em condição)
            passed = bool(result.passed) if not isinstance(result.passed, (list, np.ndarray)) else bool(np.any(result.passed))
            if not passed and self.config.get('stop_on_failure', True):
                break
        
        return results
    
    def _apply_single_filter(
        self,
        filter_type: FilterType,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray] = None
    ) -> FilterResult:
        """Aplica um único filtro."""
        
        if filter_type == FilterType.PHYSICS_HURST:
            return self._filter_hurst(prices)
        
        elif filter_type == FilterType.PHYSICS_ENTROPY:
            return self._filter_entropy(prices)
        
        elif filter_type == FilterType.MIN_TRADES:
            return self._filter_min_trades(
                strategy_func, data, prices,
                min_trades=int(self._param('min_trades', 'min_trades', 10))
            )
        
        elif filter_type == FilterType.MIN_TRADES_PER_WEEK:
            return self._filter_min_trades_per_week(
                strategy_func, data, prices, timestamps,
                min_trades_per_week=float(self._param('min_trades_per_week', 'min_trades_per_week', 1.0))
            )
        
        elif filter_type == FilterType.MIN_SHARPE:
            return self._filter_min_sharpe(
                strategy_func, data, prices,
                min_sharpe=float(self._param('min_sharpe', 'min_sharpe', 0.5))
            )
        
        elif filter_type == FilterType.MAX_DRAWDOWN:
            return self._filter_max_drawdown(
                strategy_func, data, prices,
                max_drawdown=float(self._param('max_drawdown', 'max_drawdown', 0.5))
            )
        
        elif filter_type == FilterType.MIN_WIN_RATE:
            return self._filter_min_win_rate(
                strategy_func, data, prices,
                min_win_rate=float(self._param('min_win_rate', 'min_win_rate', 0.3))
            )
        
        elif filter_type == FilterType.CPCV_VALIDATION:
            return self._filter_cpcv(
                strategy_func, data, prices, timestamps
            )
        
        elif filter_type == FilterType.DSR_VALIDATION:
            return self._filter_dsr(
                strategy_func, data, prices
            )
        
        elif filter_type == FilterType.FULL_VALIDATION:
            return self._filter_full_validation(
                strategy_func, data, prices, timestamps
            )

        elif filter_type == FilterType.DATA_QUALITY_CHECK:
            return self._filter_data_quality(prices, timestamps)
        
        else:
            return FilterResult(
                passed=False,
                filter_type=filter_type,
                message=f"Filtro desconhecido: {filter_type}"
            )

    def _filter_data_quality(
        self,
        prices: np.ndarray,
        timestamps: Optional[np.ndarray] = None
    ) -> FilterResult:
        """
        Filtro de qualidade de dados baseado em gaps de timestamps.
        Usa a mesma lógica do QualityCheck do cache: mede o maior gap em horas
        e compara com um limite configurado em self.config['max_allowed_data_gap_hours'].
        """
        try:
            max_gap_hours_cfg = float(self._param(FilterType.DATA_QUALITY_CHECK.value, "max_allowed_data_gap_hours", 96.0))

            # Se não há timestamps suficientes, não conseguimos medir gap; passa por segurança moderada
            if timestamps is None or len(timestamps) < 2:
                return FilterResult(
                    passed=True,
                    filter_type=FilterType.DATA_QUALITY_CHECK,
                    message="Sem timestamps suficientes para checar gaps (considerado OK por padrão)",
                    details={"max_gap_hours": 0.0, "limit_hours": max_gap_hours_cfg},
                )

            # Calcula maior gap entre candles em horas
            ts_sorted = np.sort(np.asarray(timestamps, dtype=np.int64))
            diffs = np.diff(ts_sorted)
            if len(diffs) == 0:
                max_gap_hours = 0.0
            else:
                max_gap_seconds = float(np.max(diffs))
                max_gap_hours = max_gap_seconds / 3600.0

            passed = max_gap_hours <= max_gap_hours_cfg

            if passed:
                msg = f"Max data gap: {max_gap_hours:.1f}h (limite: {max_gap_hours_cfg:.1f}h)"
            else:
                msg = (
                    f"Data gap of {max_gap_hours:.1f}h exceeds limit of "
                    f"{max_gap_hours_cfg:.1f}h"
                )

            return FilterResult(
                passed=passed,
                filter_type=FilterType.DATA_QUALITY_CHECK,
                message=msg,
                details={
                    "max_gap_hours": max_gap_hours,
                    "limit_hours": max_gap_hours_cfg,
                },
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.DATA_QUALITY_CHECK,
                message=f"Erro ao checar qualidade de dados: {e}",
            )
    
    def _filter_hurst(self, prices: np.ndarray) -> FilterResult:
        """Filtro de Hurst Exponent."""
        try:
            hurst = calculate_hurst_exponent(prices, method="R/S")
            regime = classify_market_regime(hurst)
            
            passed = regime != "random_walk"
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.PHYSICS_HURST,
                message=f"Regime: {regime} (H={hurst:.4f})",
                details={'hurst': hurst, 'regime': regime}
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.PHYSICS_HURST,
                message=f"Erro ao calcular Hurst: {e}"
            )
    
    def _filter_entropy(self, prices: np.ndarray) -> FilterResult:
        """Filtro de Entropia de Shannon."""
        try:
            entropy = calculate_shannon_entropy(prices, window=min(252, len(prices)//2))
            avg_entropy = np.mean(entropy)
            
            # Entropia muito baixa indica herding (perigoso)
            passed = avg_entropy > 0.2
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.PHYSICS_ENTROPY,
                message=f"Entropia média: {avg_entropy:.4f}",
                details={'avg_entropy': avg_entropy}
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.PHYSICS_ENTROPY,
                message=f"Erro ao calcular entropia: {e}"
            )
    
    def _filter_min_trades(
        self,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        min_trades: int = 10
    ) -> FilterResult:
        """Filtro de mínimo de trades."""
        try:
            entries = strategy_func(data)
            if len(entries) != len(prices):
                entries = np.resize(entries, len(prices))
            entries = entries.astype(bool)
            
            # Holding adaptativo
            signal_ratio = np.sum(entries) / len(prices) if len(prices) > 0 else 0
            holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
            exits = np.roll(entries, holding)
            exits[:holding] = False
            
            metrics = fast_backtest(prices, entries, exits, fees=0.001)
            
            # Garante que num_trades é escalar antes de comparar
            num_trades = int(metrics.num_trades)
            passed = num_trades >= min_trades
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.MIN_TRADES,
                message=f"Trades: {num_trades} (mínimo: {min_trades})",
                details={'num_trades': num_trades, 'min_trades': min_trades}
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.MIN_TRADES,
                message=f"Erro: {e}"
            )
    
    def _filter_min_trades_per_week(
        self,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray],
        min_trades_per_week: float = 1.0
    ) -> FilterResult:
        """Filtro de mínimo de trades por semana."""
        try:
            entries = strategy_func(data)
            if len(entries) != len(prices):
                entries = np.resize(entries, len(prices))
            entries = entries.astype(bool)
            
            # Holding adaptativo
            signal_ratio = np.sum(entries) / len(prices) if len(prices) > 0 else 0
            holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
            exits = np.roll(entries, holding)
            exits[:holding] = False
            
            metrics = fast_backtest(prices, entries, exits, fees=0.001)
            
            # Calcula trades por semana
            if timestamps is not None and len(timestamps) > 1:
                import pandas as pd
                start_time = pd.to_datetime(timestamps[0])
                end_time = pd.to_datetime(timestamps[-1])
                duration_weeks = (end_time - start_time).total_seconds() / (7 * 24 * 3600)
            else:
                duration_weeks = len(prices) / 7.0
            
            # Garante que num_trades é escalar antes de calcular
            num_trades = int(metrics.num_trades)
            trades_per_week = num_trades / duration_weeks if duration_weeks > 0 else 0.0
            passed = trades_per_week >= min_trades_per_week
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.MIN_TRADES_PER_WEEK,
                message=f"Trades/semana: {trades_per_week:.2f} (mínimo: {min_trades_per_week})",
                details={
                    'trades_per_week': trades_per_week,
                    'min_trades_per_week': min_trades_per_week,
                    'num_trades': num_trades
                }
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.MIN_TRADES_PER_WEEK,
                message=f"Erro: {e}"
            )
    
    def _filter_min_sharpe(
        self,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        min_sharpe: float = 0.5
    ) -> FilterResult:
        """Filtro de Sharpe mínimo."""
        try:
            entries = strategy_func(data)
            if len(entries) != len(prices):
                entries = np.resize(entries, len(prices))
            entries = entries.astype(bool)
            
            # Holding adaptativo
            signal_ratio = np.sum(entries) / len(prices) if len(prices) > 0 else 0
            holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
            exits = np.roll(entries, holding)
            exits[:holding] = False
            
            metrics = fast_backtest(prices, entries, exits, fees=0.001)
            
            # Garante que sharpe é escalar antes de comparar
            sharpe = float(metrics.sharpe_ratio)
            passed = sharpe >= min_sharpe
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.MIN_SHARPE,
                message=f"Sharpe: {sharpe:.4f} (mínimo: {min_sharpe})",
                details={'sharpe': sharpe, 'min_sharpe': min_sharpe}
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.MIN_SHARPE,
                message=f"Erro: {e}"
            )
    
    def _filter_max_drawdown(
        self,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        max_drawdown: float = 0.5
    ) -> FilterResult:
        """Filtro de drawdown máximo."""
        try:
            entries = strategy_func(data)
            if len(entries) != len(prices):
                entries = np.resize(entries, len(prices))
            entries = entries.astype(bool)
            
            # Holding adaptativo
            signal_ratio = np.sum(entries) / len(prices) if len(prices) > 0 else 0
            holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
            exits = np.roll(entries, holding)
            exits[:holding] = False
            
            metrics = fast_backtest(prices, entries, exits, fees=0.001)
            
            # Garante que max_drawdown é escalar antes de comparar
            dd = abs(float(metrics.max_drawdown))
            passed = dd <= max_drawdown
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.MAX_DRAWDOWN,
                message=f"Drawdown: {dd*100:.2f}% (máximo: {max_drawdown*100:.2f}%)",
                details={'drawdown': dd, 'max_drawdown': max_drawdown}
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.MAX_DRAWDOWN,
                message=f"Erro: {e}"
            )
    
    def _filter_min_win_rate(
        self,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        min_win_rate: float = 0.3
    ) -> FilterResult:
        """Filtro de win rate mínimo."""
        try:
            entries = strategy_func(data)
            if len(entries) != len(prices):
                entries = np.resize(entries, len(prices))
            entries = entries.astype(bool)
            
            # Holding adaptativo
            signal_ratio = np.sum(entries) / len(prices) if len(prices) > 0 else 0
            holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
            exits = np.roll(entries, holding)
            exits[:holding] = False
            
            metrics = fast_backtest(prices, entries, exits, fees=0.001)
            
            # Garante que win_rate é escalar antes de comparar
            win_rate = float(metrics.win_rate)
            passed = win_rate >= min_win_rate
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.MIN_WIN_RATE,
                message=f"Win Rate: {win_rate*100:.2f}% (mínimo: {min_win_rate*100:.2f}%)",
                details={'win_rate': win_rate, 'min_win_rate': min_win_rate}
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.MIN_WIN_RATE,
                message=f"Erro: {e}"
            )
    
    def _filter_cpcv(
        self,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray]
    ) -> FilterResult:
        """Filtro de validação CPCV."""
        try:
            from CryptoQuant.validation import run_cpcv_validation
            
            results = run_cpcv_validation(
                strategy_func=strategy_func,
                data=data,
                prices=prices,
                timestamps=timestamps,
                min_trades_per_week=1.0
            )
            
            passed = results['passed']
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.CPCV_VALIDATION,
                message=f"CPCV: {results['num_splits']} splits, Sharpe médio: {results['mean_sharpe']:.4f}",
                details=results
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.CPCV_VALIDATION,
                message=f"Erro: {e}"
            )
    
    def _filter_dsr(
        self,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray
    ) -> FilterResult:
        """Filtro de validação DSR."""
        try:
            from CryptoQuant.validation import run_cpcv_validation, calculate_dsr
            
            # Primeiro roda CPCV para obter Sharpe
            cpcv_results = run_cpcv_validation(
                strategy_func=strategy_func,
                data=data,
                prices=prices
            )
            
            if cpcv_results['num_splits'] == 0:
                return FilterResult(
                    passed=False,
                    filter_type=FilterType.DSR_VALIDATION,
                    message="CPCV falhou, não é possível calcular DSR"
                )
            
            # Calcula DSR
            dsr_results = calculate_dsr(
                sharpe_ratio=cpcv_results['mean_sharpe'],
                num_tests=100,  # Assumindo 100 estratégias testadas
                num_observations=len(prices)
            )
            
            passed = dsr_results['passed']
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.DSR_VALIDATION,
                message=f"DSR: {dsr_results['dsr']:.4f}, Confiança: {dsr_results['confidence']*100:.2f}%",
                details=dsr_results
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.DSR_VALIDATION,
                message=f"Erro: {e}"
            )
    
    def _filter_full_validation(
        self,
        strategy_func,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray]
    ) -> FilterResult:
        """Filtro de validação completa (CPCV + DSR)."""
        try:
            results = validate_strategy(
                strategy_func=strategy_func,
                data=data,
                prices=prices,
                timestamps=timestamps,
                num_tests=100,
                min_trades_per_week=1.0,
                min_sharpe=0.5,
                min_confidence=0.95
            )
            
            passed = results['passed']
            
            return FilterResult(
                passed=passed,
                filter_type=FilterType.FULL_VALIDATION,
                message=f"Validação completa: {'APROVADA' if passed else 'REPROVADA'}",
                details=results
            )
        except Exception as e:
            return FilterResult(
                passed=False,
                filter_type=FilterType.FULL_VALIDATION,
                message=f"Erro: {e}"
            )
