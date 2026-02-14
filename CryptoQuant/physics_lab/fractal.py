"""
Fractal Module - Cálculo do Expoente de Hurst

Implementa cálculo robusto do Expoente de Hurst para detecção de
persistência/anti-persistência de tendência e classificação de regime de mercado.

Fundamentação Teórica (Seção 5.2 do manifesto):
- H ≈ 0.5: Passeio Aleatório (Ruído) - Nenhuma estratégia técnica deve operar
- 0.5 < H ≤ 1.0: Persistência (Tendência) - Priorizar Trend Following
- 0 ≤ H < 0.5: Anti-persistência (Reversão) - Priorizar Mean Reversion

O sistema deve verificar se o regime fractal atual (H) é condizente
com a lógica da estratégia antes de operar.
"""

from typing import Optional, Union, Literal
import numpy as np
from numpy.typing import NDArray
import polars as pl
try:
    import nolds
    HAS_NOLDS = True
except ImportError:
    HAS_NOLDS = False
    import warnings
    warnings.warn("nolds não instalado. Usando implementação customizada.")


def calculate_hurst_exponent(
    prices: Union[pl.Series, NDArray, list],
    method: Literal["R/S", "DFA", "nolds"] = "R/S",
    max_lag: Optional[int] = None
) -> float:
    """
    Calcula o Expoente de Hurst usando método R/S (Rescaled Range) ou DFA.
    
    Método R/S (Rescaled Range Analysis):
    - Clássico e robusto para séries financeiras
    - Calcula a relação entre range e desvio padrão em diferentes escalas
    
    Método DFA (Detrended Fluctuation Analysis):
    - Mais robusto para séries não estacionárias
    - Remove tendências locais antes de calcular flutuações
    
    Args:
        prices: Série de preços (ou retornos)
        method: Método de cálculo ('R/S', 'DFA', ou 'nolds' para usar biblioteca)
        max_lag: Lag máximo para análise (padrão: len(prices) // 4)
        
    Returns:
        Expoente de Hurst (float entre 0 e 1)
    """
    # Converte para NumPy array
    if isinstance(prices, pl.Series):
        data = prices.to_numpy()
    elif isinstance(prices, list):
        data = np.array(prices)
    else:
        data = np.asarray(prices)
    
    if len(data) < 10:
        raise ValueError("Série muito curta para cálculo de Hurst (mínimo 10 pontos)")
    
    # Usa nolds se disponível e solicitado
    if method == "nolds" and HAS_NOLDS:
        try:
            # nolds.hurst_rs é otimizado e testado
            H = nolds.hurst_rs(data)
            return float(H)
        except Exception as e:
            # Fallback para implementação customizada
            method = "R/S"
    
    if method == "R/S":
        return _hurst_rs(data, max_lag)
    elif method == "DFA":
        return _hurst_dfa(data, max_lag)
    else:
        raise ValueError(f"Método '{method}' não suportado. Use 'R/S', 'DFA' ou 'nolds'")


def _hurst_rs(data: NDArray, max_lag: Optional[int] = None) -> float:
    """
    Implementação do método R/S (Rescaled Range) para cálculo de Hurst.
    
    Algoritmo:
    1. Divide série em janelas de tamanho crescente
    2. Para cada janela, calcula range rescalado (R/S)
    3. Ajusta regressão: log(R/S) = H * log(n) + c
    4. H é o coeficiente angular (Hurst exponent)
    """
    n = len(data)
    if max_lag is None:
        max_lag = n // 4
    
    # Converte preços em retornos se necessário (detecta se são preços)
    if np.all(data > 0) and np.std(np.diff(data)) / np.mean(data) < 0.1:
        # Parece ser preços, converte para retornos logarítmicos
        returns = np.diff(np.log(data))
    else:
        # Já são retornos
        returns = data[1:] - data[:-1] if len(data) > 1 else data
    
    n_returns = len(returns)
    if n_returns < 10:
        returns = data  # Usa dados originais se conversão falhou
    
    lags = []
    rs_values = []
    
    # Testa diferentes tamanhos de janela (lags)
    for lag in range(10, min(max_lag, n_returns // 2), max(1, n_returns // 20)):
        # Divide série em janelas de tamanho 'lag'
        n_windows = n_returns // lag
        if n_windows < 2:
            continue
        
        rs_window = []
        
        for i in range(n_windows):
            window = returns[i * lag:(i + 1) * lag]
            
            # Calcula média da janela
            mean_window = np.mean(window)
            
            # Calcula desvios acumulados (mean-adjusted)
            deviations = window - mean_window
            cumulative_deviations = np.cumsum(deviations)
            
            # Range (R)
            R = np.max(cumulative_deviations) - np.min(cumulative_deviations)
            
            # Desvio padrão (S)
            S = np.std(window)
            
            # R/S ratio (evita divisão por zero)
            if S > 0:
                rs_window.append(R / S)
        
        if rs_window:
            # Média de R/S para este lag
            lags.append(lag)
            rs_values.append(np.mean(rs_window))
    
    if len(lags) < 2:
        # Fallback: retorna 0.5 (random walk) se não há dados suficientes
        return 0.5
    
    # Regressão linear: log(R/S) = H * log(lag) + c
    log_lags = np.log(lags)
    log_rs = np.log(rs_values)
    
    # Ajuste linear (mínimos quadrados)
    H = np.polyfit(log_lags, log_rs, 1)[0]
    
    # Garante que H está no range válido [0, 1]
    H = np.clip(H, 0.0, 1.0)
    
    return float(H)


def _hurst_dfa(data: NDArray, max_lag: Optional[int] = None) -> float:
    """
    Implementação do método DFA (Detrended Fluctuation Analysis).
    
    DFA é mais robusto que R/S para séries não estacionárias porque
    remove tendências locais antes de calcular flutuações.
    """
    n = len(data)
    if max_lag is None:
        max_lag = n // 4
    
    # Converte para retornos se necessário
    if np.all(data > 0) and np.std(np.diff(data)) / np.mean(data) < 0.1:
        returns = np.diff(np.log(data))
    else:
        returns = data[1:] - data[:-1] if len(data) > 1 else data
    
    n_returns = len(returns)
    if n_returns < 10:
        returns = data
    
    # Integra série (soma cumulativa)
    y = np.cumsum(returns - np.mean(returns))
    
    scales = []
    fluctuations = []
    
    # Testa diferentes escalas
    for scale in range(10, min(max_lag, n_returns // 2), max(1, n_returns // 20)):
        n_segments = n_returns // scale
        if n_segments < 2:
            continue
        
        F_n = []
        
        for i in range(n_segments):
            segment = y[i * scale:(i + 1) * scale]
            x = np.arange(len(segment))
            
            # Ajusta polinômio de ordem 1 (tendência linear)
            coeffs = np.polyfit(x, segment, 1)
            trend = np.polyval(coeffs, x)
            
            # Flutuação (desvio da tendência)
            fluctuation = np.sqrt(np.mean((segment - trend) ** 2))
            F_n.append(fluctuation)
        
        if F_n:
            scales.append(scale)
            fluctuations.append(np.mean(F_n))
    
    if len(scales) < 2:
        return 0.5  # Fallback
    
    # Regressão: log(F(n)) = H * log(n) + c
    log_scales = np.log(scales)
    log_fluctuations = np.log(fluctuations)
    
    H = np.polyfit(log_scales, log_fluctuations, 1)[0]
    H = np.clip(H, 0.0, 1.0)
    
    return float(H)


def calculate_rolling_hurst(
    prices: Union[pl.Series, NDArray],
    window: int = 252,
    method: Literal["R/S", "DFA", "nolds"] = "R/S"
) -> Union[pl.Series, NDArray]:
    """
    Calcula Hurst Exponent em janela rolante para análise temporal de regime.
    
    Útil para detectar mudanças de regime: quando H muda de >0.5 para <0.5,
    o mercado transicionou de tendência para reversão (ou vice-versa).
    
    Args:
        prices: Série de preços
        window: Tamanho da janela rolante
        method: Método de cálculo de Hurst
        
    Returns:
        Série de valores de Hurst (mesmo tipo de entrada)
    """
    if isinstance(prices, pl.Series):
        prices_array = prices.to_numpy()
        return_series = True
    else:
        prices_array = np.asarray(prices)
        return_series = False
    
    n = len(prices_array)
    hurst_values = []
    
    for i in range(window, n + 1):
        window_data = prices_array[i - window:i]
        H = calculate_hurst_exponent(window_data, method=method)
        hurst_values.append(H)
    
    # Preenche início com NaN
    hurst_padded = [np.nan] * (window - 1) + hurst_values
    
    if return_series:
        return pl.Series("hurst_exponent", hurst_padded)
    else:
        return np.array(hurst_padded)


def classify_market_regime(hurst: float) -> str:
    """
    Classifica regime de mercado baseado no Expoente de Hurst.
    
    Args:
        hurst: Valor do Expoente de Hurst
        
    Returns:
        String descrevendo o regime: 'random_walk', 'trending', 'mean_reverting'
    """
    if abs(hurst - 0.5) < 0.05:
        return "random_walk"
    elif hurst > 0.5:
        return "trending"
    else:
        return "mean_reverting"


def is_strategy_compatible(
    strategy_type: Literal["trend_following", "mean_reversion"],
    hurst: float,
    threshold: float = 0.1
) -> bool:
    """
    Verifica se uma estratégia é compatível com o regime atual do mercado.
    
    Uma estratégia de tendência operando em regime de reversão será dizimada.
    Esta função implementa o filtro de regime mencionado no manifesto.
    
    Args:
        strategy_type: Tipo de estratégia ('trend_following' ou 'mean_reversion')
        hurst: Expoente de Hurst atual
        threshold: Margem de tolerância (padrão: 0.1)
        
    Returns:
        True se estratégia é compatível com o regime
    """
    if strategy_type == "trend_following":
        # Estratégia de tendência requer H > 0.5
        return hurst > (0.5 + threshold)
    elif strategy_type == "mean_reversion":
        # Estratégia de reversão requer H < 0.5
        return hurst < (0.5 - threshold)
    else:
        raise ValueError(f"Tipo de estratégia desconhecido: {strategy_type}")
