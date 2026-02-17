"""
Post-Mining Validator - Validação Rigorosa Pós-Mineração

Aplica testes estatísticos avançados (CPCV+DSR, Monte Carlo, Econofísica)
nas estratégias já mineradas para validação final.

Este processo é separado da mineração para não impactar a velocidade
de descoberta de candidatos.
"""

import numpy as np
from typing import Dict, Any, Optional, Callable, List
from dataclasses import dataclass, field
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    """Resultado da validação pós-mineração."""
    strategy_id: str
    
    # Testes básicos
    passed_basic: bool = False
    sharpe_ratio: float = 0.0
    total_return: float = 0.0
    num_trades: int = 0
    max_drawdown: float = 0.0
    win_rate: float = 0.0
    
    # CPCV + DSR
    passed_cpcv: bool = False
    cpcv_mean_sharpe: float = 0.0
    cpcv_std_sharpe: float = 0.0
    cpcv_min_sharpe: float = 0.0
    dsr_value: float = 0.0
    dsr_pvalue: float = 1.0
    
    # Monte Carlo
    passed_monte_carlo: bool = False
    mc_pass_rate: float = 0.0
    mc_mean_sharpe: float = 0.0
    mc_robust: bool = False
    
    # Econofísica
    passed_econophysics: bool = False
    hurst_exponent: float = 0.5
    market_regime: str = "unknown"
    shannon_entropy: float = 0.0
    
    # Walk-Forward
    passed_walk_forward: bool = False
    wf_mean_oos_sharpe: float = 0.0
    wf_stability_ratio: float = 0.0
    
    # Multi-Timeframe
    passed_multi_tf: bool = False
    tf_results: Dict[str, float] = field(default_factory=dict)
    
    # Resultado final
    overall_passed: bool = False
    overall_score: float = 0.0
    validation_timestamp: str = ""
    errors: List[str] = field(default_factory=list)


class PostMiningValidator:
    """
    Validador pós-mineração para aplicar testes rigorosos.
    
    Executa validações em lote nas estratégias candidatas encontradas
    pela mineração rápida.
    """
    
    def __init__(
        self,
        min_sharpe: float = 0.3,
        min_cpcv_sharpe: float = 0.2,
        min_mc_pass_rate: float = 0.6,
        min_hurst: float = 0.4,
        max_hurst: float = 0.6,
        min_wf_stability: float = 0.5,
        require_all_tf_positive: bool = False
    ):
        """
        Inicializa o validador.
        
        Args:
            min_sharpe: Sharpe mínimo nos testes básicos
            min_cpcv_sharpe: Sharpe mínimo no CPCV
            min_mc_pass_rate: Taxa mínima de aprovação no Monte Carlo
            min_hurst: Hurst mínimo (evita mercados aleatórios)
            max_hurst: Hurst máximo (evita tendências extremas)
            min_wf_stability: Estabilidade mínima no Walk-Forward
            require_all_tf_positive: Se True, exige Sharpe positivo em todos os TFs
        """
        self.min_sharpe = min_sharpe
        self.min_cpcv_sharpe = min_cpcv_sharpe
        self.min_mc_pass_rate = min_mc_pass_rate
        self.min_hurst = min_hurst
        self.max_hurst = max_hurst
        self.min_wf_stability = min_wf_stability
        self.require_all_tf_positive = require_all_tf_positive
    
    def validate_strategy(
        self,
        strategy_id: str,
        strategy_func: Callable,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray] = None,
        run_cpcv: bool = True,
        run_monte_carlo: bool = True,
        run_econophysics: bool = True,
        run_walk_forward: bool = False,
        run_multi_tf: bool = False,
        additional_timeframes: Dict[str, Dict[str, np.ndarray]] = None
    ) -> ValidationResult:
        """
        Executa validação completa em uma estratégia.
        
        Args:
            strategy_id: ID da estratégia
            strategy_func: Função compilada da estratégia
            data: Dados de mercado (dict com OHLCV)
            prices: Array de preços
            timestamps: Array de timestamps (opcional)
            run_cpcv: Se True, executa CPCV+DSR
            run_monte_carlo: Se True, executa Monte Carlo
            run_econophysics: Se True, executa testes de econofísica
            run_walk_forward: Se True, executa Walk-Forward
            run_multi_tf: Se True, executa Multi-Timeframe
            additional_timeframes: Dados de outros timeframes para MTF
            
        Returns:
            ValidationResult com todos os resultados
        """
        result = ValidationResult(
            strategy_id=strategy_id,
            validation_timestamp=datetime.now().isoformat()
        )
        
        try:
            # 1. Teste Básico (backtest simples)
            self._run_basic_test(result, strategy_func, data, prices)
            
            # 2. CPCV + DSR
            if run_cpcv:
                self._run_cpcv_test(result, strategy_func, data, prices, timestamps)
            
            # 3. Monte Carlo
            if run_monte_carlo:
                self._run_monte_carlo_test(result, strategy_func, data, prices)
            
            # 4. Econofísica (Hurst, Entropy)
            if run_econophysics:
                self._run_econophysics_test(result, data, prices)
            
            # 5. Walk-Forward
            if run_walk_forward:
                self._run_walk_forward_test(result, strategy_func, data, prices, timestamps)
            
            # 6. Multi-Timeframe
            if run_multi_tf and additional_timeframes:
                self._run_multi_tf_test(result, strategy_func, additional_timeframes)
            
            # Calcula resultado final
            self._calculate_overall(result)
            
        except Exception as e:
            result.errors.append(f"Erro geral: {e}")
            logger.error(f"Erro na validação de {strategy_id}: {e}", exc_info=True)
        
        return result
    
    def _run_basic_test(
        self,
        result: ValidationResult,
        strategy_func: Callable,
        data: Dict[str, np.ndarray],
        prices: np.ndarray
    ):
        """Executa teste básico de backtest."""
        try:
            from CryptoQuant.simulation.fast_backtester import fast_backtest
            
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
            
            result.sharpe_ratio = float(metrics.sharpe_ratio)
            result.total_return = float(metrics.total_return)
            result.num_trades = int(metrics.num_trades)
            result.max_drawdown = float(metrics.max_drawdown)
            result.win_rate = float(metrics.win_rate)
            
            result.passed_basic = result.sharpe_ratio >= self.min_sharpe
            
        except Exception as e:
            result.errors.append(f"Erro no teste básico: {e}")
    
    def _run_cpcv_test(
        self,
        result: ValidationResult,
        strategy_func: Callable,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray]
    ):
        """Executa CPCV + DSR."""
        try:
            from CryptoQuant.validation import run_cpcv_validation, validate_strategy_with_dsr
            
            cpcv_results = run_cpcv_validation(
                strategy_func=strategy_func,
                data=data,
                prices=prices,
                timestamps=timestamps,
                n_groups=6,
                test_size=2,
                min_trades_per_week=0.0,
                apply_physics_filters=False
            )
            
            result.cpcv_mean_sharpe = float(cpcv_results.get('mean_sharpe', 0.0))
            result.cpcv_std_sharpe = float(cpcv_results.get('std_sharpe', 0.0))
            result.cpcv_min_sharpe = float(cpcv_results.get('min_sharpe', 0.0))
            
            # DSR
            if result.cpcv_mean_sharpe > 0:
                dsr_results = validate_strategy_with_dsr(
                    sharpe_ratio=result.cpcv_mean_sharpe,
                    num_tests=100,
                    num_observations=len(prices),
                    min_confidence=0.95
                )
                result.dsr_value = float(dsr_results.get('dsr', 0.0))
                result.dsr_pvalue = float(dsr_results.get('p_value', 1.0))
            
            result.passed_cpcv = (
                result.cpcv_mean_sharpe >= self.min_cpcv_sharpe and
                result.dsr_pvalue < 0.05
            )
            
        except Exception as e:
            result.errors.append(f"Erro no CPCV: {e}")
    
    def _run_monte_carlo_test(
        self,
        result: ValidationResult,
        strategy_func: Callable,
        data: Dict[str, np.ndarray],
        prices: np.ndarray
    ):
        """Executa simulação de Monte Carlo."""
        try:
            from CryptoQuant.evolution.monte_carlo import MonteCarloSimulator
            
            mc = MonteCarloSimulator(n_simulations=50)
            mc_results = mc.evaluate_robustness(
                strategy_func=strategy_func,
                base_data=data,
                base_prices=prices,
                min_pass_rate=self.min_mc_pass_rate,
                min_sharpe=self.min_sharpe
            )
            
            result.mc_pass_rate = float(mc_results.get('pass_rate', 0.0))
            result.mc_mean_sharpe = float(mc_results.get('mean_sharpe', 0.0))
            result.mc_robust = bool(mc_results.get('robust', False))
            
            result.passed_monte_carlo = (
                result.mc_pass_rate >= self.min_mc_pass_rate and
                result.mc_robust
            )
            
        except Exception as e:
            result.errors.append(f"Erro no Monte Carlo: {e}")
    
    def _run_econophysics_test(
        self,
        result: ValidationResult,
        data: Dict[str, np.ndarray],
        prices: np.ndarray
    ):
        """Executa testes de econofísica."""
        try:
            from CryptoQuant.physics_lab import (
                calculate_hurst_exponent,
                classify_market_regime,
                calculate_shannon_entropy
            )
            
            # Hurst Exponent
            result.hurst_exponent = float(calculate_hurst_exponent(prices, method="R/S"))
            result.market_regime = classify_market_regime(result.hurst_exponent)
            
            # Shannon Entropy (usa nanmean: série tem NaN no início por janela incompleta)
            entropy = calculate_shannon_entropy(prices, window=min(252, len(prices)//2))
            if isinstance(entropy, np.ndarray):
                valid = np.isfinite(entropy)
                result.shannon_entropy = float(np.nanmean(entropy)) if np.any(valid) else 0.0
            else:
                result.shannon_entropy = float(entropy) if np.isfinite(entropy) else 0.0
            
            # Verifica se o mercado é adequado para a estratégia
            result.passed_econophysics = (
                self.min_hurst <= result.hurst_exponent <= self.max_hurst and
                result.market_regime != "random_walk"
            )
            
        except Exception as e:
            result.errors.append(f"Erro na econofísica: {e}")
    
    def _run_walk_forward_test(
        self,
        result: ValidationResult,
        strategy_func: Callable,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray]
    ):
        """Executa Walk-Forward Analysis."""
        try:
            from CryptoQuant.validation.walk_forward import walk_forward_analysis
            
            wf_result = walk_forward_analysis(
                strategy_func=strategy_func,
                data=data,
                prices=prices,
                timestamps=timestamps,
                n_periods=5,
                train_ratio=0.7,
                min_trades=5
            )
            
            result.wf_mean_oos_sharpe = float(wf_result.mean_oos_sharpe)
            result.wf_stability_ratio = float(wf_result.stability_ratio)
            
            result.passed_walk_forward = (
                result.wf_mean_oos_sharpe >= self.min_sharpe and
                result.wf_stability_ratio >= self.min_wf_stability
            )
            
        except Exception as e:
            result.errors.append(f"Erro no Walk-Forward: {e}")
    
    def _run_multi_tf_test(
        self,
        result: ValidationResult,
        strategy_func: Callable,
        timeframes: Dict[str, Dict[str, np.ndarray]]
    ):
        """Executa teste Multi-Timeframe."""
        try:
            from CryptoQuant.simulation.fast_backtester import fast_backtest
            
            tf_results = {}
            all_positive = True
            
            for tf_name, tf_data in timeframes.items():
                try:
                    prices = tf_data.get('close', np.array([]))
                    entries = strategy_func(tf_data)
                    
                    if len(entries) != len(prices):
                        entries = np.resize(entries, len(prices))
                    entries = entries.astype(bool)
                    
                    signal_ratio = np.sum(entries) / len(prices) if len(prices) > 0 else 0
                    holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
                    exits = np.roll(entries, holding)
                    exits[:holding] = False
                    
                    metrics = fast_backtest(prices, entries, exits, fees=0.001)
                    sharpe = float(metrics.sharpe_ratio)
                    tf_results[tf_name] = sharpe
                    
                    if sharpe <= 0:
                        all_positive = False
                        
                except Exception as e:
                    tf_results[tf_name] = -999.0
                    all_positive = False
            
            result.tf_results = tf_results
            
            if self.require_all_tf_positive:
                result.passed_multi_tf = all_positive
            else:
                # Pelo menos metade dos TFs deve ser positivo
                positive_count = sum(1 for s in tf_results.values() if s > 0)
                result.passed_multi_tf = positive_count >= len(tf_results) / 2
            
        except Exception as e:
            result.errors.append(f"Erro no Multi-TF: {e}")
    
    def _calculate_overall(self, result: ValidationResult):
        """Calcula resultado geral e score."""
        # Pontuação por teste
        scores = []
        weights = []
        
        if result.passed_basic:
            scores.append(1.0)
            weights.append(1.0)
        else:
            scores.append(0.0)
            weights.append(1.0)
        
        if result.passed_cpcv:
            scores.append(1.0)
            weights.append(1.5)  # CPCV tem peso maior
        elif result.cpcv_mean_sharpe > 0:
            scores.append(0.5)
            weights.append(1.5)
        else:
            scores.append(0.0)
            weights.append(1.5)
        
        if result.passed_monte_carlo:
            scores.append(1.0)
            weights.append(1.0)
        elif result.mc_pass_rate > 0.5:
            scores.append(0.5)
            weights.append(1.0)
        else:
            scores.append(0.0)
            weights.append(1.0)
        
        if result.passed_econophysics:
            scores.append(1.0)
            weights.append(0.5)  # Econofísica tem peso menor
        else:
            scores.append(0.0)
            weights.append(0.5)
        
        # Calcula score ponderado (0 a 1)
        if sum(weights) > 0:
            result.overall_score = sum(s * w for s, w in zip(scores, weights)) / sum(weights)
        else:
            result.overall_score = 0.0
        
        # Número de testes que passou (básico + validações)
        num_passed = sum([
            result.passed_basic,
            result.passed_cpcv,
            result.passed_monte_carlo,
            result.passed_econophysics,
            result.passed_walk_forward,
            result.passed_multi_tf
        ])
        
        # Critérios de aprovação: básico aprovado + pelo menos 3 testes no total (ex.: básico + CPCV + MC)
        # e score ponderado >= 0.5 (evita aprovar com muitos testes falhados)
        MIN_TESTS_PASSED = 3
        MIN_OVERALL_SCORE = 0.5
        result.overall_passed = (
            result.passed_basic
            and num_passed >= MIN_TESTS_PASSED
            and result.overall_score >= MIN_OVERALL_SCORE
        )
    
    def validate_batch(
        self,
        strategies: List[Dict[str, Any]],
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray] = None,
        **kwargs
    ) -> List[ValidationResult]:
        """
        Valida um lote de estratégias.
        
        Args:
            strategies: Lista de dicts com 'id' e 'func'
            data: Dados de mercado
            prices: Preços
            timestamps: Timestamps
            **kwargs: Parâmetros adicionais para validate_strategy
            
        Returns:
            Lista de ValidationResult
        """
        results = []
        total = len(strategies)
        
        for i, strat in enumerate(strategies):
            logger.info(f"Validando estratégia {i+1}/{total}: {strat['id']}")
            
            result = self.validate_strategy(
                strategy_id=strat['id'],
                strategy_func=strat['func'],
                data=data,
                prices=prices,
                timestamps=timestamps,
                **kwargs
            )
            results.append(result)
        
        # Resumo
        passed = sum(1 for r in results if r.overall_passed)
        logger.info(f"Validação concluída: {passed}/{total} aprovadas")
        
        return results
