"""
Toolbox Module - Configuração do DEAP para Strongly Typed Genetic Programming

Configura o toolbox do DEAP com STGP, definindo tipos, primitivas e terminais
conforme especificado no manifesto técnico (Seção 3).

Versão 2.0: Inclui indicadores técnicos completos como building blocks.
"""

import random
import operator
from functools import partial
import numpy as np
from deap import base, creator, tools, gp
from typing import Dict, Any, List, Tuple

from .primitives import (
    get_primitive_set,
    PRIMITIVE_ARITHMETIC,
    PRIMITIVE_COMPARISON,
    PRIMITIVE_LOGICAL,
    logical_and,
    logical_or,
    logical_not,
    logical_xor,
    vector_if_then_else,
)
from .terminals import get_terminal_set, TERMINAL_MARKET_DATA, TERMINAL_TECHNICAL, TERMINAL_PHYSICS
from .indicators import (
    # Médias Móveis
    sma, ema, wma, dema, tema,
    # Momentum
    rsi, stochastic_k, stochastic_d, cci, williams_r, roc, momentum,
    # Tendência
    macd_line, macd_signal, macd_histogram, adx, aroon_up, aroon_down, aroon_oscillator,
    # Volatilidade
    atr, bollinger_upper, bollinger_lower, bollinger_width, bollinger_pctb,
    keltner_upper, keltner_lower,
    # Volume
    obv, mfi, vwap, ad_line,
    # Price Action
    highest_high, lowest_low, is_higher_high, is_lower_low,
    is_bullish_candle, is_bearish_candle, is_doji, is_hammer,
    # Série Temporal
    shift, diff, pct_change,
    get_indicator_functions,
)


# ============================================================================
# DEFINIÇÃO DE TIPOS PARA STGP
# ============================================================================

# Cria tipos para STGP se ainda não existirem
if not hasattr(creator, "FitnessMax"):
    creator.create("FitnessMax", base.Fitness, weights=(1.0,))

if not hasattr(creator, "Individual"):
    creator.create("Individual", gp.PrimitiveTree, fitness=creator.FitnessMax)


# ============================================================================
# CONFIGURAÇÃO DO TOOLBOX
# ============================================================================

def create_toolbox(
    pset: gp.PrimitiveSetTyped,
    min_tree_height: int = 2,
    max_tree_height: int = 6,
    crossover_prob: float = 0.7,
    mutation_prob: float = 0.3,
    terminal_prob: float = 0.2
) -> base.Toolbox:
    """
    Cria e configura o toolbox do DEAP para STGP.
    
    Args:
        pset: PrimitiveSetTyped configurado com primitivas e terminais
        min_tree_height: Altura mínima da árvore GP
        max_tree_height: Altura máxima da árvore GP
        crossover_prob: Probabilidade de crossover
        mutation_prob: Probabilidade de mutação
        terminal_prob: Probabilidade de selecionar terminal vs primitiva
        
    Returns:
        Toolbox configurado do DEAP
    """
    toolbox = base.Toolbox()
    
    # Registra funções de criação
    toolbox.register("expr", gp.genHalfAndHalf, pset=pset, min_=min_tree_height, max_=max_tree_height)
    toolbox.register("individual", tools.initIterate, creator.Individual, toolbox.expr)
    toolbox.register("population", tools.initRepeat, list, toolbox.individual)
    
    # Registra operadores genéticos
    toolbox.register("evaluate", lambda x: (0.0,))  # Placeholder - será substituído
    toolbox.register("select", tools.selTournament, tournsize=3)
    toolbox.register("mate", gp.cxOnePoint)
    toolbox.register("expr_mut", gp.genFull, min_=0, max_=2)
    toolbox.register("mutate", gp.mutUniform, expr=toolbox.expr_mut, pset=pset)
    
    # Estatísticas
    stats = tools.Statistics(lambda ind: ind.fitness.values)
    stats.register("avg", np.mean)
    stats.register("std", np.std)
    stats.register("min", np.min)
    stats.register("max", np.max)
    toolbox.stats = stats
    
    # Limita altura das árvores
    toolbox.decorate("mate", gp.staticLimit(key=operator.attrgetter("height"), max_value=17))
    toolbox.decorate("mutate", gp.staticLimit(key=operator.attrgetter("height"), max_value=17))
    
    return toolbox


# ============================================================================
# CRIAÇÃO DO PRIMITIVE SET TIPADO
# ============================================================================

def create_primitive_set(
    include_physics: bool = True,
    include_technical: bool = True
) -> gp.PrimitiveSetTyped:
    """
    Cria PrimitiveSetTyped com todas as primitivas e terminais.
    
    Args:
        include_physics: Se True, inclui terminais de econofísica (Hurst, Entropia)
        include_technical: Se True, inclui indicadores técnicos
        
    Returns:
        PrimitiveSetTyped configurado
    """
    # Define tipos
    float_type = float
    bool_type = bool
    array_type = np.ndarray
    data_type = dict
    
    # Cria primitive set
    # O input é um dict com dados de mercado, retorna array booleano
    pset = gp.PrimitiveSetTyped("MAIN", [data_type], array_type, "IN")
    # Garante que funções numpy usadas em constantes tenham símbolos válidos no contexto
    pset.context["np"] = np
    pset.context["array"] = np.array
    
    # ============================================================================
    # PRIMITIVA: Retorna o dict de dados (necessário para DEAP começar a árvore)
    # ============================================================================
    # Nota: Na verdade, não precisamos disso porque todas as primitivas já recebem
    # o dict como entrada. O problema é que o DEAP precisa de uma primitiva que
    # retorne dict para poder construir a árvore. Mas como todas as nossas primitivas
    # que recebem dict retornam array, precisamos de uma primitiva identidade.
    def data_identity(data: dict) -> dict:
        """Primitiva identidade que retorna o dict de dados de entrada."""
        return data
    
    pset.addPrimitive(data_identity, [data_type], data_type, name="data")
    
    # ============================================================================
    # PRIMITIVAS DE ACESSO A DADOS (Extraem valores do dict de entrada)
    # ============================================================================
    
    # Cria funções wrapper que extraem campos específicos do dict
    def make_data_accessor(key: str):
        """Cria função que acessa um campo específico do dict de dados."""
        def accessor(data: dict) -> np.ndarray:
            result = data.get(key, np.array([]))
            if len(result) == 0:
                # Se não encontrado, retorna array vazio do tipo correto
                close = data.get('close', np.array([]))
                if len(close) > 0:
                    return np.zeros_like(close)
            return result
        return accessor
    
    # Adiciona acessores de dados de mercado como primitivas
    market_keys = ['open', 'high', 'low', 'close', 'volume']
    for key in market_keys:
        func = make_data_accessor(key)
        pset.addPrimitive(func, [data_type], array_type, name=f"get_{key}")
    
    # ============================================================================
    # PRIMITIVAS ARITMÉTICAS (operam em arrays)
    # ============================================================================
    def make_array_op(op_func, name_suffix=""):
        """Cria operação aritmética que funciona com arrays."""
        def array_op(arr1: np.ndarray, arr2: np.ndarray) -> np.ndarray:
            if len(arr1) == 0 or len(arr2) == 0:
                return np.array([])
            min_len = min(len(arr1), len(arr2))
            try:
                return op_func(arr1[:min_len], arr2[:min_len])
            except:
                return np.zeros(min_len)
        return array_op
    
    for name, (func, input_types, output_type) in PRIMITIVE_ARITHMETIC.items():
        if name in ['add', 'sub', 'mul', 'div']:
            wrapped_func = make_array_op(func)
            pset.addPrimitive(wrapped_func, [array_type, array_type], array_type, name=name)
    
    # ============================================================================
    # PRIMITIVAS DE COMPARAÇÃO (operam em arrays, retornam bool arrays)
    # ============================================================================
    def make_array_comp(comp_func):
        """Cria comparação que funciona com arrays."""
        def array_comp(arr1: np.ndarray, arr2: np.ndarray) -> np.ndarray:
            if len(arr1) == 0 or len(arr2) == 0:
                return np.array([], dtype=bool)
            min_len = min(len(arr1), len(arr2))
            try:
                result = comp_func(arr1[:min_len], arr2[:min_len])
                return result.astype(bool) if isinstance(result, np.ndarray) else np.full(min_len, bool(result), dtype=bool)
            except:
                return np.zeros(min_len, dtype=bool)
        return array_comp
    
    for name, (func, input_types, output_type) in PRIMITIVE_COMPARISON.items():
        if name in ['gt', 'lt', 'ge', 'le', 'eq', 'ne']:
            wrapped_func = make_array_comp(func)
            pset.addPrimitive(wrapped_func, [array_type, array_type], array_type, name=name)
    
    # ============================================================================
    # PRIMITIVAS LÓGICAS VETORIZADAS (operam em bool arrays)
    # ============================================================================
    def make_array_logic(logic_func):
        """Cria operação lógica que funciona com arrays (np.logical_*)."""
        def array_logic(arr1: np.ndarray, arr2: np.ndarray) -> np.ndarray:
            if len(arr1) == 0 or len(arr2) == 0:
                return np.array([], dtype=bool)
            min_len = min(len(arr1), len(arr2))
            try:
                return logic_func(arr1[:min_len], arr2[:min_len]).astype(bool)
            except Exception:
                return np.zeros(min_len, dtype=bool)
        return array_logic
    
    for name, (func, input_types, output_type) in PRIMITIVE_LOGICAL.items():
        if name == 'logical_and':
            wrapped_func = make_array_logic(logical_and)
            pset.addPrimitive(wrapped_func, [array_type, array_type], array_type, name=name)
        elif name == 'logical_or':
            wrapped_func = make_array_logic(logical_or)
            pset.addPrimitive(wrapped_func, [array_type, array_type], array_type, name=name)
        elif name == 'logical_xor':
            wrapped_func = make_array_logic(logical_xor)
            pset.addPrimitive(wrapped_func, [array_type, array_type], array_type, name=name)
        elif name == 'logical_not':
            def array_not(arr: np.ndarray) -> np.ndarray:
                if len(arr) == 0:
                    return np.array([], dtype=bool)
                return logical_not(arr)
            pset.addPrimitive(array_not, [array_type], array_type, name=name)
        elif name == 'v_if':
            # cond, out1, out2 -> array_type
            def array_if(cond: np.ndarray, out1: np.ndarray, out2: np.ndarray) -> np.ndarray:
                return vector_if_then_else(cond, out1, out2)
            pset.addPrimitive(array_if, [array_type, array_type, array_type], array_type, name=name)
    
    # Adiciona constantes evolutivas (Ephemeral Constants)
    # Nota: No DEAP, constantes são valores simples, não arrays
    # Mas podemos criar primitivas que criam arrays constantes
    def make_const_array(value: float) -> np.ndarray:
        """Cria função que retorna array constante (será preenchido no runtime)."""
        def const_array(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([])
            return np.full(len(close), value, dtype=float)
        return const_array
    
    # Adiciona algumas constantes comuns como primitivas
    # NOTA: Substitui ponto por underscore no nome para evitar erros de sintaxe na compilação
    for const_val in [0.0, 1.0, 10.0, 50.0, 100.0]:
        func = make_const_array(const_val)
        # Substitui ponto por underscore no nome (ex: const_100_0 em vez de const_100.0)
        name = f"const_{const_val}".replace('.', '_')
        pset.addPrimitive(func, [data_type], array_type, name=name)
    
    # ============================================================================
    # PRIMITIVAS DE TRADING COMPOSTAS (SINAIS PRÉ-FABRICADOS)
    # Estas são combinações úteis que geram sinais de entrada diretamente
    # ============================================================================
    
    # === CROSSOVERS DE MÉDIAS MÓVEIS (retornam sinais booleanos) ===
    def make_sma_crossover(fast_period: int, slow_period: int):
        """SMA rápida cruza acima da SMA lenta."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            fast = sma(close, fast_period)
            slow = sma(close, slow_period)
            fast = np.nan_to_num(fast, nan=close[0])
            slow = np.nan_to_num(slow, nan=close[0])
            # Cruza acima: fast estava abaixo e agora está acima
            prev_fast = np.roll(fast, 1)
            prev_slow = np.roll(slow, 1)
            cross_up = (prev_fast <= prev_slow) & (fast > slow)
            cross_up[0] = False
            return cross_up.astype(float)  # Retorna float para compatibilidade
        return signal
    
    def make_sma_above(fast_period: int, slow_period: int):
        """SMA rápida acima da SMA lenta (tendência de alta)."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            fast = sma(close, fast_period)
            slow = sma(close, slow_period)
            fast = np.nan_to_num(fast, nan=close[0])
            slow = np.nan_to_num(slow, nan=close[0])
            return (fast > slow).astype(float)
        return signal
    
    # Adiciona crossovers populares
    crossover_pairs = [(5, 20), (10, 50), (20, 50), (50, 200)]
    for fast, slow in crossover_pairs:
        pset.addPrimitive(make_sma_crossover(fast, slow), [data_type], array_type, name=f"sma_cross_{fast}_{slow}")
        pset.addPrimitive(make_sma_above(fast, slow), [data_type], array_type, name=f"sma_above_{fast}_{slow}")
    
    # === RSI OVERBOUGHT/OVERSOLD ===
    def make_rsi_oversold(period: int, threshold: float):
        """RSI abaixo do threshold (oversold = sinal de compra)."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            rsi_vals = rsi(close, period)
            rsi_vals = np.nan_to_num(rsi_vals, nan=50.0)
            return (rsi_vals < threshold).astype(float)
        return signal
    
    def make_rsi_overbought(period: int, threshold: float):
        """RSI acima do threshold (overbought)."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            rsi_vals = rsi(close, period)
            rsi_vals = np.nan_to_num(rsi_vals, nan=50.0)
            return (rsi_vals > threshold).astype(float)
        return signal
    
    # RSI com diferentes thresholds
    pset.addPrimitive(make_rsi_oversold(14, 30), [data_type], array_type, name="rsi_oversold_30")
    pset.addPrimitive(make_rsi_oversold(14, 40), [data_type], array_type, name="rsi_oversold_40")
    pset.addPrimitive(make_rsi_overbought(14, 70), [data_type], array_type, name="rsi_overbought_70")
    pset.addPrimitive(make_rsi_overbought(14, 60), [data_type], array_type, name="rsi_overbought_60")
    
    # === BREAKOUTS DE PREÇO ===
    def make_price_breakout_high(period: int):
        """Preço cruza acima da máxima do período."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            high = data.get('high', close)
            if len(close) == 0:
                return np.array([False])
            hh = highest_high(high, period)
            hh = np.nan_to_num(hh, nan=high[0] if len(high) > 0 else 0)
            prev_hh = np.roll(hh, 1)
            breakout = (close > prev_hh).astype(float)
            breakout[0] = 0
            return breakout
        return signal
    
    def make_price_breakout_low(period: int):
        """Preço cruza abaixo da mínima do período (para shorts ou evitar)."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            low = data.get('low', close)
            if len(close) == 0:
                return np.array([False])
            ll = lowest_low(low, period)
            ll = np.nan_to_num(ll, nan=low[0] if len(low) > 0 else 0)
            prev_ll = np.roll(ll, 1)
            breakdown = (close < prev_ll).astype(float)
            breakdown[0] = 0
            return breakdown
        return signal
    
    for period in [10, 20, 50]:
        pset.addPrimitive(make_price_breakout_high(period), [data_type], array_type, name=f"breakout_high_{period}")
        pset.addPrimitive(make_price_breakout_low(period), [data_type], array_type, name=f"breakout_low_{period}")
    
    # === BOLLINGER BAND SIGNALS ===
    def make_bb_below_lower():
        """Preço abaixo da banda inferior (oversold)."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            lower = bollinger_lower(close, 20, 2.0)
            lower = np.nan_to_num(lower, nan=close[0])
            return (close < lower).astype(float)
        return signal
    
    def make_bb_above_upper():
        """Preço acima da banda superior (overbought)."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            upper = bollinger_upper(close, 20, 2.0)
            upper = np.nan_to_num(upper, nan=close[0])
            return (close > upper).astype(float)
        return signal
    
    pset.addPrimitive(make_bb_below_lower(), [data_type], array_type, name="bb_oversold")
    pset.addPrimitive(make_bb_above_upper(), [data_type], array_type, name="bb_overbought")
    
    # === MACD SIGNALS ===
    def make_macd_cross_up():
        """MACD cruza acima da linha de sinal."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            macd = macd_line(close, 12, 26)
            sig = macd_signal(close, 12, 26, 9)
            macd = np.nan_to_num(macd, nan=0)
            sig = np.nan_to_num(sig, nan=0)
            prev_macd = np.roll(macd, 1)
            prev_sig = np.roll(sig, 1)
            cross = ((prev_macd <= prev_sig) & (macd > sig)).astype(float)
            cross[0] = 0
            return cross
        return signal
    
    def make_macd_positive():
        """MACD acima de zero (momentum positivo)."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            macd = macd_line(close, 12, 26)
            macd = np.nan_to_num(macd, nan=0)
            return (macd > 0).astype(float)
        return signal
    
    pset.addPrimitive(make_macd_cross_up(), [data_type], array_type, name="macd_cross_up")
    pset.addPrimitive(make_macd_positive(), [data_type], array_type, name="macd_positive")
    
    # === PRICE VS MA SIGNALS ===
    def make_price_above_sma(period: int):
        """Preço acima da SMA."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            ma = sma(close, period)
            ma = np.nan_to_num(ma, nan=close[0])
            return (close > ma).astype(float)
        return signal
    
    for period in [20, 50, 200]:
        pset.addPrimitive(make_price_above_sma(period), [data_type], array_type, name=f"price_above_sma_{period}")
    
    # === MOMENTUM SIGNALS ===
    def make_momentum_positive(period: int):
        """Momentum positivo (preço subindo)."""
        def signal(data: dict) -> np.ndarray:
            close = data.get('close', np.array([]))
            if len(close) == 0:
                return np.array([False])
            mom = momentum(close, period)
            mom = np.nan_to_num(mom, nan=0)
            return (mom > 0).astype(float)
        return signal
    
    for period in [5, 10, 20]:
        pset.addPrimitive(make_momentum_positive(period), [data_type], array_type, name=f"momentum_pos_{period}")
    
    # === VOLUME SIGNALS ===
    def make_volume_spike(multiplier: float):
        """Volume acima da média * multiplicador."""
        def signal(data: dict) -> np.ndarray:
            volume = data.get('volume', np.array([]))
            if len(volume) == 0:
                return np.array([False])
            vol_ma = sma(volume, 20)
            vol_ma = np.nan_to_num(vol_ma, nan=volume[0] if len(volume) > 0 else 1)
            vol_ma = np.where(vol_ma == 0, 1, vol_ma)  # Evita divisão por zero
            return (volume > vol_ma * multiplier).astype(float)
        return signal
    
    pset.addPrimitive(make_volume_spike(1.5), [data_type], array_type, name="volume_spike_1_5")
    pset.addPrimitive(make_volume_spike(2.0), [data_type], array_type, name="volume_spike_2_0")
    
    # ============================================================================
    # INDICADORES TÉCNICOS COMO PRIMITIVAS (versão simplificada)
    # ============================================================================
    if include_technical:
        # Períodos comuns para indicadores
        COMMON_PERIODS = [10, 20, 50]  # Reduzido para menos primitivas
        
        # === MÉDIAS MÓVEIS ===
        def make_sma_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = sma(close, period)
                # Preenche NaN com primeiro valor válido para evitar problemas
                if np.any(np.isnan(result)):
                    first_valid = result[~np.isnan(result)][0] if np.any(~np.isnan(result)) else 0.0
                    result = np.nan_to_num(result, nan=first_valid)
                return result
            return indicator
        
        def make_ema_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = ema(close, period)
                if np.any(np.isnan(result)):
                    first_valid = result[~np.isnan(result)][0] if np.any(~np.isnan(result)) else 0.0
                    result = np.nan_to_num(result, nan=first_valid)
                return result
            return indicator
        
        for period in COMMON_PERIODS:
            pset.addPrimitive(make_sma_indicator(period), [data_type], array_type, name=f"sma_{period}")
            pset.addPrimitive(make_ema_indicator(period), [data_type], array_type, name=f"ema_{period}")
        
        # === MOMENTUM ===
        def make_rsi_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = rsi(close, period)
                result = np.nan_to_num(result, nan=50.0)  # 50 é neutro para RSI
                return result
            return indicator
        
        for period in [7, 14, 21]:
            pset.addPrimitive(make_rsi_indicator(period), [data_type], array_type, name=f"rsi_{period}")
        
        def make_stochastic_k_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                high = data.get('high', np.array([]))
                low = data.get('low', np.array([]))
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = stochastic_k(high, low, close, period)
                result = np.nan_to_num(result, nan=50.0)
                return result
            return indicator
        
        pset.addPrimitive(make_stochastic_k_indicator(14), [data_type], array_type, name="stoch_k_14")
        
        def make_cci_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                high = data.get('high', np.array([]))
                low = data.get('low', np.array([]))
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = cci(high, low, close, period)
                result = np.nan_to_num(result, nan=0.0)
                return result
            return indicator
        
        pset.addPrimitive(make_cci_indicator(20), [data_type], array_type, name="cci_20")
        
        def make_williams_r_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                high = data.get('high', np.array([]))
                low = data.get('low', np.array([]))
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = williams_r(high, low, close, period)
                result = np.nan_to_num(result, nan=-50.0)
                return result
            return indicator
        
        pset.addPrimitive(make_williams_r_indicator(14), [data_type], array_type, name="willr_14")
        
        def make_roc_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = roc(close, period)
                result = np.nan_to_num(result, nan=0.0)
                return result
            return indicator
        
        for period in [10, 20]:
            pset.addPrimitive(make_roc_indicator(period), [data_type], array_type, name=f"roc_{period}")
        
        # === TENDÊNCIA ===
        def make_macd_line_indicator():
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = macd_line(close, 12, 26)
                result = np.nan_to_num(result, nan=0.0)
                return result
            return indicator
        
        def make_macd_signal_indicator():
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = macd_signal(close, 12, 26, 9)
                result = np.nan_to_num(result, nan=0.0)
                return result
            return indicator
        
        def make_macd_histogram_indicator():
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = macd_histogram(close, 12, 26, 9)
                result = np.nan_to_num(result, nan=0.0)
                return result
            return indicator
        
        pset.addPrimitive(make_macd_line_indicator(), [data_type], array_type, name="macd_line")
        pset.addPrimitive(make_macd_signal_indicator(), [data_type], array_type, name="macd_signal")
        pset.addPrimitive(make_macd_histogram_indicator(), [data_type], array_type, name="macd_hist")
        
        def make_adx_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                high = data.get('high', np.array([]))
                low = data.get('low', np.array([]))
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = adx(high, low, close, period)
                result = np.nan_to_num(result, nan=25.0)  # 25 é neutro para ADX
                return result
            return indicator
        
        pset.addPrimitive(make_adx_indicator(14), [data_type], array_type, name="adx_14")
        
        # === VOLATILIDADE ===
        def make_atr_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                high = data.get('high', np.array([]))
                low = data.get('low', np.array([]))
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = atr(high, low, close, period)
                result = np.nan_to_num(result, nan=0.0)
                return result
            return indicator
        
        pset.addPrimitive(make_atr_indicator(14), [data_type], array_type, name="atr_14")
        
        def make_bollinger_upper_indicator(period: int, std: float):
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = bollinger_upper(close, period, std)
                result = np.nan_to_num(result, nan=close[0] if len(close) > 0 else 0.0)
                return result
            return indicator
        
        def make_bollinger_lower_indicator(period: int, std: float):
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = bollinger_lower(close, period, std)
                result = np.nan_to_num(result, nan=close[0] if len(close) > 0 else 0.0)
                return result
            return indicator
        
        def make_bollinger_pctb_indicator(period: int, std: float):
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = bollinger_pctb(close, period, std)
                result = np.nan_to_num(result, nan=0.5)  # 0.5 = no meio das bandas
                return result
            return indicator
        
        pset.addPrimitive(make_bollinger_upper_indicator(20, 2.0), [data_type], array_type, name="bb_upper_20")
        pset.addPrimitive(make_bollinger_lower_indicator(20, 2.0), [data_type], array_type, name="bb_lower_20")
        pset.addPrimitive(make_bollinger_pctb_indicator(20, 2.0), [data_type], array_type, name="bb_pctb_20")
        
        # === VOLUME ===
        def make_obv_indicator():
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                volume = data.get('volume', np.array([]))
                if len(close) == 0 or len(volume) == 0:
                    return np.array([])
                result = obv(close, volume)
                return result
            return indicator
        
        def make_mfi_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                high = data.get('high', np.array([]))
                low = data.get('low', np.array([]))
                close = data.get('close', np.array([]))
                volume = data.get('volume', np.array([]))
                if len(close) == 0 or len(volume) == 0:
                    return np.array([])
                result = mfi(high, low, close, volume, period)
                result = np.nan_to_num(result, nan=50.0)
                return result
            return indicator
        
        pset.addPrimitive(make_obv_indicator(), [data_type], array_type, name="obv")
        pset.addPrimitive(make_mfi_indicator(14), [data_type], array_type, name="mfi_14")
        
        # === PRICE ACTION ===
        def make_highest_high_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                high = data.get('high', np.array([]))
                if len(high) == 0:
                    return np.array([])
                result = highest_high(high, period)
                result = np.nan_to_num(result, nan=high[0] if len(high) > 0 else 0.0)
                return result
            return indicator
        
        def make_lowest_low_indicator(period: int):
            def indicator(data: dict) -> np.ndarray:
                low = data.get('low', np.array([]))
                if len(low) == 0:
                    return np.array([])
                result = lowest_low(low, period)
                result = np.nan_to_num(result, nan=low[0] if len(low) > 0 else 0.0)
                return result
            return indicator
        
        for period in [10, 20, 50]:
            pset.addPrimitive(make_highest_high_indicator(period), [data_type], array_type, name=f"hh_{period}")
            pset.addPrimitive(make_lowest_low_indicator(period), [data_type], array_type, name=f"ll_{period}")
        
        def make_is_bullish_candle_indicator():
            def indicator(data: dict) -> np.ndarray:
                open_ = data.get('open', np.array([]))
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = is_bullish_candle(open_, close)
                return result.astype(float)  # Converte para float para compatibilidade
            return indicator
        
        def make_is_bearish_candle_indicator():
            def indicator(data: dict) -> np.ndarray:
                open_ = data.get('open', np.array([]))
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = is_bearish_candle(open_, close)
                return result.astype(float)
            return indicator
        
        pset.addPrimitive(make_is_bullish_candle_indicator(), [data_type], array_type, name="is_bullish")
        pset.addPrimitive(make_is_bearish_candle_indicator(), [data_type], array_type, name="is_bearish")
        
        # === SÉRIE TEMPORAL ===
        def make_shift_indicator(periods: int):
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = shift(close, periods)
                result = np.nan_to_num(result, nan=close[0] if len(close) > 0 else 0.0)
                return result
            return indicator
        
        for periods in [1, 5, 10]:
            pset.addPrimitive(make_shift_indicator(periods), [data_type], array_type, name=f"shift_{periods}")
        
        def make_pct_change_indicator(periods: int):
            def indicator(data: dict) -> np.ndarray:
                close = data.get('close', np.array([]))
                if len(close) == 0:
                    return np.array([])
                result = pct_change(close, periods)
                result = np.nan_to_num(result, nan=0.0)
                return result
            return indicator
        
        for periods in [1, 5, 10]:
            pset.addPrimitive(make_pct_change_indicator(periods), [data_type], array_type, name=f"pct_chg_{periods}")
    
    # ============================================================================
    # TERMINAIS: Arrays usando Ephemeral Constants (gerados dinamicamente)
    # ============================================================================
    # Usa Ephemeral Constants para criar arrays que serão preenchidos no runtime
    # Nota: Usa functools.partial para permitir pickling (necessário para DEAP)
    
    def make_ephemeral_array(value: float):
        """Cria função que retorna array (será chamada durante geração)."""
        # Retorna uma função que cria array vazio (será preenchido no runtime)
        # Na verdade, retornamos um array pequeno que será expandido
        return np.array([value], dtype=float)
    
    # Adiciona alguns arrays como Ephemeral Constants usando partial
    # Nota: Estes arrays serão pequenos inicialmente, mas serão usados como base
    for const_val in [0.0, 1.0]:
        func = partial(make_ephemeral_array, const_val)
        pset.addEphemeralConstant(f"array_{const_val}", func, array_type)
    
    return pset
