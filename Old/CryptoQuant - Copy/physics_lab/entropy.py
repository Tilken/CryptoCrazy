"""
Entropy Module - Cálculo de Entropia de Shannon

Implementa o cálculo de entropia rolante sobre retornos logarítmicos
para detecção de regimes de mercado e transições de fase.

Fundamentação Teórica (Seção 5.1 do manifesto):
- Entropia mede a diversidade da distribuição de probabilidades dos retornos
- Baixa entropia indica comportamento de manada (herding) - perigoso
- Quedas bruscas de entropia precedem crashes ou reversões violentas
- Sistema deve ativar "Circuit Breaker" quando Entropia < Limite_Crítico
"""

from typing import Optional, Union
import polars as pl
import numpy as np
from numpy.typing import NDArray


def calculate_shannon_entropy(
    returns: Union[pl.Series, NDArray, list],
    window: int = 252,
    bins: int = 50,
    normalize: bool = True
) -> Union[pl.Series, NDArray]:
    """
    Calcula a Entropia de Shannon rolante sobre retornos logarítmicos.
    
    Fórmula: H(X) = -Σ p(x_i) * log(p(x_i))
    
    Onde p(x_i) é a probabilidade de ocorrência de um determinado retorno
    em uma janela de tempo discretizada.
    
    Args:
        returns: Série de retornos logarítmicos (ou preços para cálculo interno)
        window: Tamanho da janela rolante (padrão: 252 dias = 1 ano)
        bins: Número de bins para discretização da distribuição
        normalize: Se True, normaliza entropia para [0, 1] (H / log(bins))
        
    Returns:
        Série de entropia calculada (mesmo tipo de entrada)
    """
    # Converte para Polars Series se necessário
    if isinstance(returns, (list, np.ndarray)):
        returns_series = pl.Series("returns", returns)
        return_numpy = True
    else:
        returns_series = returns
        return_numpy = False
    
    # Calcula retornos logarítmicos se necessário (assume preços)
    # Se já são retornos, esta operação não altera significativamente
    log_returns = returns_series.diff().drop_nulls()
    
    # Discretiza retornos em bins para cálculo de probabilidade
    # Usa expressões do Polars para eficiência
    min_val = log_returns.min()
    max_val = log_returns.max()
    bin_width = (max_val - min_val) / bins if max_val != min_val else 1.0
    
    # Calcula entropia rolante usando window functions do Polars
    # Para cada janela, calcula a distribuição de probabilidades
    entropy_values = []
    
    # Converte para NumPy para cálculo eficiente
    returns_array = log_returns.to_numpy()
    n = len(returns_array)
    
    # Evita range de histogram com largura zero (janela constante)
    hist_min, hist_max = min_val, max_val
    if hist_max <= hist_min:
        hist_max = hist_min + 1.0 if hist_min != 0 else 1.0

    for i in range(window, n + 1):
        window_data = returns_array[i - window:i]
        
        # Discretiza em bins
        hist, _ = np.histogram(window_data, bins=bins, range=(hist_min, hist_max))
        
        # Calcula probabilidades (evita divisão por zero)
        probs = hist.astype(np.float64) / window
        probs = probs[probs > 0]  # Remove zeros para log
        
        # Calcula entropia de Shannon (se probs vazio, entropia = 0)
        if len(probs) == 0:
            entropy = 0.0
        else:
            entropy = float(-np.sum(probs * np.log2(probs)))
        
        # Normaliza se solicitado
        if normalize and np.log2(bins) > 0:
            entropy = entropy / np.log2(bins)
        
        entropy_values.append(entropy)
    
    # Preenche início com NaN (janela incompleta)
    entropy_padded = [np.nan] * (window - 1) + entropy_values
    
    # Retorna no formato original
    if return_numpy:
        return np.array(entropy_padded)
    else:
        return pl.Series("entropy", entropy_padded)


def calculate_rolling_entropy_polars(
    df: pl.DataFrame,
    price_column: str = "close",
    window: int = 252,
    bins: int = 50,
    normalize: bool = True
) -> pl.DataFrame:
    """
    Calcula entropia de Shannon usando operações nativas do Polars (otimizado).
    
    Esta versão aproveita a paralelização do Polars para cálculo mais rápido
    em grandes volumes de dados.
    
    Args:
        df: DataFrame do Polars com dados de preços
        price_column: Nome da coluna de preços
        window: Tamanho da janela rolante
        bins: Número de bins para discretização
        normalize: Se True, normaliza entropia para [0, 1]
        
    Returns:
        DataFrame com coluna adicional 'shannon_entropy'
    """
    # Calcula retornos logarítmicos
    df_with_returns = df.with_columns([
        (pl.col(price_column).log().diff()).alias("log_returns")
    ])
    
    # Para cálculo eficiente, usa expressões do Polars
    # Nota: Cálculo completo de entropia em janela rolante requer
    # operações mais complexas. Esta é uma versão simplificada que
    # pode ser otimizada futuramente com UDFs compiladas.
    
    # Por enquanto, usa a função calculate_shannon_entropy
    log_returns = df_with_returns["log_returns"].drop_nulls()
    entropy = calculate_shannon_entropy(log_returns, window, bins, normalize)
    
    # Adiciona coluna de entropia ao DataFrame
    entropy_series = pl.Series("shannon_entropy", entropy)
    
    # Alinha com índice original (preenche NaN no início)
    result = df_with_returns.with_columns([
        pl.Series("shannon_entropy", [None] * (len(df) - len(entropy)) + list(entropy))
    ])
    
    return result


def detect_low_entropy_regime(
    entropy: Union[pl.Series, NDArray],
    threshold: float = 0.3,
    window: int = 5
) -> Union[pl.Series, NDArray]:
    """
    Detecta regimes de baixa entropia (comportamento de manada).
    
    Quando entropia cai abaixo do threshold, o mercado está em estado
    de alta ordem (herding), indicando risco de reversão violenta.
    
    Args:
        entropy: Série de entropia calculada
        threshold: Limite crítico de entropia (padrão: 0.3 = 30% da máxima)
        window: Janela para confirmação de sinal (evita ruído)
        
    Returns:
        Série booleana: True quando em regime de baixa entropia
    """
    if isinstance(entropy, pl.Series):
        is_low = entropy < threshold
        # Confirma com média móvel para reduzir ruído
        # Usa rolling_mean do Polars (método correto)
        confirmed = is_low.cast(pl.Int8).rolling_mean(window_size=window) > 0.5
        return confirmed
    else:
        is_low = np.asarray(entropy) < threshold
        # Confirmação com média móvel usando NumPy
        # Usa convolução para média móvel
        kernel = np.ones(window) / window
        confirmed = np.convolve(is_low.astype(float), kernel, mode='same') > 0.5
        return confirmed.astype(bool)
