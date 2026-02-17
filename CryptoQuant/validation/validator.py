"""
Validator Module - Validação Completa de Estratégias

Integra CPCV, DSR e filtros de requisitos (trades por semana) para validação
completa de estratégias genéticas.
"""

import numpy as np
from typing import Dict, Any, Callable, Optional
from datetime import timedelta
import pandas as pd

from .cpcv import run_cpcv_validation
from .dsr import calculate_dsr, validate_strategy_with_dsr


def validate_strategy(
    strategy_func: Callable,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    timestamps: Optional[np.ndarray] = None,
    fees: float = 0.001,
    num_tests: int = 1,
    min_trades_per_week: float = 1.0,
    min_sharpe: float = 0.5,
    min_confidence: float = 0.95,
    apply_physics_filters: bool = True,
    cpcv_n_groups: int = 6,
    cpcv_test_size: int = 2
) -> Dict[str, Any]:
    """
    Validação completa de estratégia usando CPCV + DSR + Filtros.
    
    Esta função integra todos os métodos de validação estatística:
    1. Combinatorial Purged Cross-Validation (CPCV)
    2. Deflated Sharpe Ratio (DSR)
    3. Filtro de mínimo de trades por semana
    
    Args:
        strategy_func: Função compilada da estratégia GP
        data: Dicionário com dados de mercado e indicadores
        prices: Array de preços (close)
        timestamps: Array de timestamps (para calcular trades por semana)
        fees: Taxa de comissão
        num_tests: Número total de estratégias testadas (para DSR)
        min_trades_per_week: Mínimo de trades por semana requerido
        min_sharpe: Sharpe mínimo requerido
        min_confidence: Confiança mínima do DSR (padrão: 95%)
        apply_physics_filters: Se True, aplica filtros de física
        cpcv_n_groups: Número de grupos para CPCV
        cpcv_test_size: Número de grupos de teste
        
    Returns:
        Dicionário com resultados completos da validação:
        - cpcv_results: Resultados do CPCV
        - dsr_results: Resultados do DSR
        - passed: Se a estratégia passou em todos os testes
        - summary: Resumo textual
    """
    # 1. Executa CPCV
    cpcv_results = run_cpcv_validation(
        strategy_func=strategy_func,
        data=data,
        prices=prices,
        timestamps=timestamps,
        fees=fees,
        n_groups=cpcv_n_groups,
        test_size=cpcv_test_size,
        min_trades_per_week=min_trades_per_week,
        apply_physics_filters=apply_physics_filters
    )
    
    # 2. Calcula DSR se CPCV passou
    # Garante que num_splits é escalar antes de comparar
    num_splits_raw = cpcv_results.get('num_splits', 0)
    if isinstance(num_splits_raw, (list, np.ndarray)):
        num_splits_val = int(np.max(num_splits_raw)) if len(num_splits_raw) > 0 else 0
    else:
        num_splits_val = int(num_splits_raw)
    
    if num_splits_val > 0:
        # Garante que mean_sharpe é escalar antes de usar
        mean_sharpe_raw = cpcv_results.get('mean_sharpe', 0.0)
        if isinstance(mean_sharpe_raw, (list, np.ndarray)):
            mean_sharpe = float(np.mean(mean_sharpe_raw)) if len(mean_sharpe_raw) > 0 else 0.0
        else:
            mean_sharpe = float(mean_sharpe_raw)
        
        num_observations = len(prices)
        
        dsr_results = validate_strategy_with_dsr(
            sharpe_ratio=mean_sharpe,
            num_tests=num_tests,
            num_observations=num_observations,
            min_confidence=min_confidence,
            min_sharpe=min_sharpe
        )
    else:
        dsr_results = {
            'dsr': -np.inf,
            'p_value': 1.0,
            'confidence': 0.0,
            'passed_validation': False
        }
    
    # 3. Verifica requisito de trades por semana
    # Garante que trades_per_week é escalar/numérico antes de comparar
    trades_per_week_raw = cpcv_results.get('trades_per_week', 0.0)
    if isinstance(trades_per_week_raw, (list, np.ndarray)):
        trades_per_week = float(np.mean(trades_per_week_raw)) if len(trades_per_week_raw) > 0 else 0.0
    elif isinstance(trades_per_week_raw, dict):
        # Alguns fluxos podem retornar um dicionário com estatísticas;
        # tenta extrair um valor numérico representativo.
        candidate = trades_per_week_raw.get('value')
        if candidate is None:
            candidate = trades_per_week_raw.get('mean')
        if candidate is None:
            # Procura o primeiro valor numérico no dict
            for v in trades_per_week_raw.values():
                if isinstance(v, (int, float)):
                    candidate = v
                    break
        trades_per_week = float(candidate) if isinstance(candidate, (int, float)) else 0.0
    else:
        trades_per_week = float(trades_per_week_raw)
    
    trades_per_week_ok = trades_per_week >= min_trades_per_week
    
    # 4. Determina se passou em todos os testes
    # Garante que todos são booleanos (não arrays)
    cpcv_passed_val = cpcv_results.get('passed', False)
    if isinstance(cpcv_passed_val, (list, np.ndarray)):
        cpcv_passed = bool(np.any(cpcv_passed_val)) if len(cpcv_passed_val) > 0 else False
    else:
        cpcv_passed = bool(cpcv_passed_val)
    
    dsr_passed_val = dsr_results.get('passed_validation', False)
    if isinstance(dsr_passed_val, (list, np.ndarray)):
        dsr_passed = bool(np.any(dsr_passed_val)) if len(dsr_passed_val) > 0 else False
    else:
        dsr_passed = bool(dsr_passed_val)
    
    trades_ok = bool(trades_per_week_ok)
    # num_splits já foi convertido acima
    splits_ok = bool(num_splits_val >= 3)
    
    passed = cpcv_passed and dsr_passed and trades_ok and splits_ok
    
    # 5. Gera resumo
    summary = _generate_summary(cpcv_results, dsr_results, passed, min_trades_per_week)
    
    return {
        'cpcv_results': cpcv_results,
        'dsr_results': dsr_results,
        'passed': passed,
        'trades_per_week_ok': trades_per_week_ok,
        'summary': summary
    }


def _generate_summary(
    cpcv_results: Dict[str, Any],
    dsr_results: Dict[str, Any],
    passed: bool,
    min_trades_per_week: float
) -> str:
    """Gera resumo textual da validação."""
    lines = []
    lines.append("=" * 60)
    lines.append("VALIDACAO COMPLETA DE ESTRATEGIA")
    lines.append("=" * 60)
    
    # Garante que todos os valores são escalares antes de usar
    # Recalcula de forma defensiva a partir de cpcv_results para evitar NameError
    raw_num_splits = cpcv_results.get('num_splits', 0)
    if isinstance(raw_num_splits, (list, np.ndarray)):
        num_splits_display = int(np.max(raw_num_splits)) if len(raw_num_splits) > 0 else 0
    else:
        num_splits_display = int(raw_num_splits)

    raw_mean_sharpe = cpcv_results.get('mean_sharpe', 0.0)
    if isinstance(raw_mean_sharpe, (list, np.ndarray)):
        mean_sharpe_display = float(np.mean(raw_mean_sharpe)) if len(raw_mean_sharpe) > 0 else 0.0
    else:
        mean_sharpe_display = float(raw_mean_sharpe)
    min_sharpe_raw = cpcv_results.get('min_sharpe', 0.0)
    min_sharpe_display = float(min_sharpe_raw) if not isinstance(min_sharpe_raw, (list, np.ndarray)) else float(np.mean(min_sharpe_raw))
    std_sharpe_raw = cpcv_results.get('std_sharpe', 0.0)
    std_sharpe_display = float(std_sharpe_raw) if not isinstance(std_sharpe_raw, (list, np.ndarray)) else float(np.mean(std_sharpe_raw))
    
    # Calcula valores booleanos a partir dos resultados (não depende de variáveis externas)
    cpcv_passed_raw = cpcv_results.get('passed', False)
    if isinstance(cpcv_passed_raw, (list, np.ndarray)):
        cpcv_passed_display = bool(np.any(cpcv_passed_raw)) if len(cpcv_passed_raw) > 0 else False
    else:
        cpcv_passed_display = bool(cpcv_passed_raw)
    
    dsr_passed_raw = dsr_results.get('passed_validation', False)
    if isinstance(dsr_passed_raw, (list, np.ndarray)):
        dsr_passed_display = bool(np.any(dsr_passed_raw)) if len(dsr_passed_raw) > 0 else False
    else:
        dsr_passed_display = bool(dsr_passed_raw)
    
    trades_per_week_raw = cpcv_results.get('trades_per_week', 0.0)
    if isinstance(trades_per_week_raw, (list, np.ndarray)):
        trades_per_week_display = float(np.mean(trades_per_week_raw)) if len(trades_per_week_raw) > 0 else 0.0
    elif isinstance(trades_per_week_raw, dict):
        # Versão "display" do mesmo tratamento defensivo usado em validate_strategy
        candidate = trades_per_week_raw.get('value')
        if candidate is None:
            candidate = trades_per_week_raw.get('mean')
        if candidate is None:
            for v in trades_per_week_raw.values():
                if isinstance(v, (int, float)):
                    candidate = v
                    break
        trades_per_week_display = float(candidate) if isinstance(candidate, (int, float)) else 0.0
    else:
        trades_per_week_display = float(trades_per_week_raw)
    
    # CPCV
    lines.append(f"\n[CPCV] Combinatorial Purged Cross-Validation:")
    lines.append(f"  Splits validos: {num_splits_display}")
    lines.append(f"  Sharpe medio: {mean_sharpe_display:.4f}")
    lines.append(f"  Sharpe minimo (cauda inferior): {min_sharpe_display:.4f}")
    lines.append(f"  Desvio padrao: {std_sharpe_display:.4f}")
    lines.append(f"  CPCV passou: {'SIM' if cpcv_passed_display else 'NAO'}")
    
    # Trades por semana
    lines.append(f"\n[TRADES] Requisito de Frequencia:")
    lines.append(f"  Trades por semana: {trades_per_week_display:.2f}")
    lines.append(f"  Minimo requerido: {min_trades_per_week:.2f}")
    lines.append(f"  Requisito atendido: {'SIM' if trades_per_week_display >= min_trades_per_week else 'NAO'}")
    
    # DSR
    lines.append(f"\n[DSR] Deflated Sharpe Ratio:")
    lines.append(f"  Sharpe observado (medio CPCV): {mean_sharpe_display:.4f}")
    dsr_val = float(dsr_results.get('dsr', 0.0)) if not isinstance(dsr_results.get('dsr', 0.0), (list, np.ndarray)) else float(np.mean(dsr_results.get('dsr', 0.0)))
    confidence_val = float(dsr_results.get('confidence', 0.0)) if not isinstance(dsr_results.get('confidence', 0.0), (list, np.ndarray)) else float(np.mean(dsr_results.get('confidence', 0.0)))
    p_value_val = float(dsr_results.get('p_value', 0.0)) if not isinstance(dsr_results.get('p_value', 0.0), (list, np.ndarray)) else float(np.mean(dsr_results.get('p_value', 0.0)))
    lines.append(f"  DSR (ajustado): {dsr_val:.4f}")
    lines.append(f"  Confianca: {confidence_val*100:.2f}%")
    lines.append(f"  P-value: {p_value_val:.4f}")
    lines.append(f"  DSR passou: {'SIM' if dsr_passed_display else 'NAO'}")
    
    # Resultado final
    lines.append(f"\n[RESULTADO FINAL]")
    lines.append(f"  Estrategia APROVADA: {'SIM' if passed else 'NAO'}")
    lines.append("=" * 60)
    
    return "\n".join(lines)
