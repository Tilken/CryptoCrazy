# Fase 4: Otimização de Portfólio - Implementação Completa

## Visão Geral

A Fase 4 implementa métodos avançados de otimização de portfólio para alocar capital entre múltiplas estratégias validadas. Utiliza **Hierarchical Risk Parity (HRP)** combinado com **Random Matrix Theory (RMT)** para produzir alocações robustas e estáveis.

## Componentes Implementados

### 1. Random Matrix Theory (RMT)
**Arquivo:** `portfolio/rmt.py`

**O que faz:**
- Filtra ruído de matrizes de correlação usando distribuição de Marchenko-Pastur
- Identifica autovalores significativos (fora do ruído teórico)
- Reconstrói matriz de correlação usando apenas componentes significativos

**Vantagens:**
- Remove correlações espúrias causadas por ruído
- Melhora estabilidade de otimizações subsequentes
- Baseado em teoria matemática rigorosa

**Funções principais:**
- `clean_correlation_matrix_rmt()`: Limpa matriz de correlação
- `marchenko_pastur_distribution()`: Calcula limites teóricos
- `filter_noise_eigenvalues()`: Filtra autovalores de ruído
- `calculate_distance_matrix()`: Converte correlação em distância

### 2. Hierarchical Risk Parity (HRP)
**Arquivo:** `portfolio/hrp.py`

**O que faz:**
- Aloca capital usando clustering hierárquico
- Não requer inversão de matriz (estável numericamente)
- Funciona mesmo com correlações altas ou matrizes singulares

**Algoritmo:**
1. Calcula matriz de distância a partir de correlação
2. Executa clustering hierárquico (linkage)
3. Reordena matriz para forma quasi-diagonal
4. Aplica bissecção recursiva baseada em variância de clusters

**Vantagens sobre Markowitz:**
- Não requer inversão de matriz de covariância
- Mais robusto out-of-sample
- Funciona com correlações altas
- Aloca baseado em estrutura hierárquica (não apenas correlação)

**Funções principais:**
- `optimize_portfolio_hrp()`: Otimização completa HRP
- `compute_linkage_matrix()`: Clustering hierárquico
- `compute_recursive_bisection()`: Alocação recursiva

### 3. Portfolio Optimizer
**Arquivo:** `portfolio/optimizer.py`

**Função principal:** `optimize_strategies_portfolio()`

Integra HRP + RMT para otimização de portfólio de estratégias:
- Alinha retornos de múltiplas estratégias
- Aplica RMT para limpar correlações
- Executa HRP para alocação
- Calcula métricas e contribuições de risco

**Recursos:**
- Limites de peso (min/max)
- Ajuste para volatilidade alvo
- Cálculo de contribuição de risco por estratégia
- Métricas completas (Sharpe, drawdown, win rate)

## Como Usar

### Exemplo Básico

```python
from CryptoQuant.portfolio import optimize_strategies_portfolio
import numpy as np

# Retornos de estratégias (cada array = uma estratégia)
strategy_returns = [
    np.array([0.01, -0.02, 0.03, ...]),  # Estratégia 1
    np.array([0.02, 0.01, -0.01, ...]),  # Estratégia 2
    # ... mais estratégias
]

# Otimiza portfólio
result = optimize_strategies_portfolio(
    strategy_returns=strategy_returns,
    strategy_names=["Estrategia_1", "Estrategia_2", ...],
    use_rmt=True,  # Usa RMT para limpar correlações
    rmt_confidence=0.95,
    min_weight=0.0,  # Peso mínimo
    max_weight=0.5,  # Peso máximo (50% por estratégia)
    target_volatility=0.15  # Volatilidade alvo (opcional)
)

# Acessa resultados
weights = result['weights']
allocations = result['strategy_allocations']
stats = result['stats']
```

### Exemplo Completo

Execute:
```bash
python CryptoQuant/example_portfolio.py
```

## Estrutura de Resultados

A função `optimize_strategies_portfolio()` retorna:

```python
{
    'weights': np.ndarray,  # Pesos do portfólio
    'strategy_allocations': {
        'Estrategia_1': {
            'weight': 0.25,  # 25% do capital
            'risk_contribution': 0.15,  # Contribuição absoluta
            'risk_contribution_pct': 30.0  # 30% do risco total
        },
        # ... outras estratégias
    },
    'covariance': np.ndarray,  # Matriz de covariância
    'correlation': np.ndarray,  # Matriz de correlação (limpa se RMT usado)
    'distance': np.ndarray,  # Matriz de distância
    'linkage_matrix': np.ndarray,  # Matriz de linkage (clustering)
    'stats': {
        'portfolio_return': float,
        'portfolio_std': float,
        'sharpe_ratio': float,
        'n_strategies': int,
        'rmt_stats': {...}  # Se RMT foi usado
    },
    'rmt_used': bool
}
```

## Integração com Sistema Existente

### Fluxo Completo

1. **Fase 1-2**: Gera estratégias usando GP
2. **Fase 3**: Valida estratégias (CPCV + DSR)
3. **Fase 4**: Otimiza portfólio de estratégias validadas (HRP + RMT)
4. **Fase 5**: Operação em produção (próxima fase)

### Exemplo de Integração

```python
# 1. Estratégias validadas (da Fase 3)
validated_strategies = [...]  # Lista de estratégias que passaram na validação

# 2. Extrai retornos históricos de cada estratégia
strategy_returns = [get_returns(strategy) for strategy in validated_strategies]

# 3. Otimiza portfólio
portfolio = optimize_strategies_portfolio(
    strategy_returns=strategy_returns,
    strategy_names=[s.name for s in validated_strategies],
    use_rmt=True
)

# 4. Usa pesos para alocar capital em produção
for strategy, weight in zip(validated_strategies, portfolio['weights']):
    allocate_capital(strategy, weight)
```

## Requisitos Técnicos

- **Scipy**: Já incluído em `requirements.txt` (usado para clustering hierárquico)
- **NumPy**: Já incluído (operações matriciais)

## Próximos Passos

- **Fase 5**: Operação em Produção (APIs, execução, monitoramento)

## Referências

- Lopez de Prado, M. (2016). Building Diversified Portfolios that Outperform Out of Sample
- Plerou, V., et al. (2002). A Random Matrix Approach to Financial Cross-Correlations
- Marchenko, V. A., & Pastur, L. A. (1967). Distribution of eigenvalues for some sets of random matrices
