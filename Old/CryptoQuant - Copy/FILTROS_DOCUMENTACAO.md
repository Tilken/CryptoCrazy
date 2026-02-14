# Documentação Completa dos Filtros - Quant Factory

## Visão Geral

O sistema Quant Factory aplica múltiplos filtros em cascata para garantir que apenas estratégias robustas e válidas sejam consideradas. Esta documentação lista todos os filtros disponíveis e como são aplicados.

## Filtros Disponíveis

### 1. Physics Filters (Filtros de Física)

#### 1.1 Hurst Exponent Filter
**Tipo:** `FilterType.PHYSICS_HURST`

**O que faz:**
- Calcula expoente de Hurst dos preços
- Classifica regime de mercado (trending, mean-reverting, random walk)
- Rejeita estratégias quando mercado está em random walk (H ≈ 0.5)

**Critério de Passagem:**
- Regime != "random_walk"
- H > 0.5 (trending) ou H < 0.5 (mean-reverting) são aceitos

**Quando usar:**
- Sempre (filtro fundamental)
- Evita operar em mercados sem memória

#### 1.2 Shannon Entropy Filter
**Tipo:** `FilterType.PHYSICS_ENTROPY`

**O que faz:**
- Calcula entropia de Shannon dos retornos
- Detecta herding behavior (entropia muito baixa)
- Rejeita estratégias quando mercado está em estado de herding

**Critério de Passagem:**
- Entropia média > 0.2
- Valores muito baixos indicam comportamento de manada (perigoso)

**Quando usar:**
- Sempre (filtro fundamental)
- Evita operar durante períodos de pânico/euforia coletiva

### 2. Performance Filters (Filtros de Performance)

#### 2.1 Minimum Trades Filter
**Tipo:** `FilterType.MIN_TRADES`

**O que faz:**
- Verifica se estratégia gera número mínimo de trades
- Evita estratégias que raramente operam

**Critério de Passagem:**
- `num_trades >= min_trades` (padrão: 10)

**Configuração:**
```python
filter_config = {'min_trades': 10}
```

#### 2.2 Minimum Trades Per Week Filter
**Tipo:** `FilterType.MIN_TRADES_PER_WEEK`

**O que faz:**
- Verifica frequência mínima de trades
- Garante que estratégia opera regularmente
- **Requisito do usuário: mínimo 1 trade por semana**

**Critério de Passagem:**
- `trades_per_week >= min_trades_per_week` (padrão: 1.0)

**Configuração:**
```python
filter_config = {'min_trades_per_week': 1.0}
```

#### 2.3 Minimum Sharpe Ratio Filter
**Tipo:** `FilterType.MIN_SHARPE`

**O que faz:**
- Verifica Sharpe Ratio mínimo
- Rejeita estratégias com retorno ajustado ao risco muito baixo

**Critério de Passagem:**
- `sharpe_ratio >= min_sharpe` (padrão: 0.5)

**Configuração:**
```python
filter_config = {'min_sharpe': 0.5}
```

#### 2.4 Maximum Drawdown Filter
**Tipo:** `FilterType.MAX_DRAWDOWN`

**O que faz:**
- Verifica drawdown máximo aceitável
- Rejeita estratégias com risco de perda muito alto

**Critério de Passagem:**
- `abs(max_drawdown) <= max_drawdown` (padrão: 0.5 = 50%)

**Configuração:**
```python
filter_config = {'max_drawdown': 0.5}
```

#### 2.5 Minimum Win Rate Filter
**Tipo:** `FilterType.MIN_WIN_RATE`

**O que faz:**
- Verifica taxa de acerto mínima
- Rejeita estratégias com muitas perdas consecutivas

**Critério de Passagem:**
- `win_rate >= min_win_rate` (padrão: 0.3 = 30%)

**Configuração:**
```python
filter_config = {'min_win_rate': 0.3}
```

### 3. Validation Filters (Filtros de Validação Estatística)

#### 3.1 CPCV Validation Filter
**Tipo:** `FilterType.CPCV_VALIDATION`

**O que faz:**
- Executa Combinatorial Purged Cross-Validation
- Testa estratégia em múltiplos splits independentes
- Verifica robustez out-of-sample

**Critério de Passagem:**
- Pelo menos 3 splits válidos
- Sharpe médio > 0
- Cauda inferior (min_sharpe) > -0.5

**Quando usar:**
- Para validação rigorosa
- Antes de considerar estratégia para produção

#### 3.2 DSR Validation Filter
**Tipo:** `FilterType.DSR_VALIDATION`

**O que faz:**
- Calcula Deflated Sharpe Ratio
- Ajusta para multiple testing
- Verifica se Sharpe é devido à habilidade ou sorte

**Critério de Passagem:**
- DSR > 0
- Confiança >= 95% (padrão)
- Sharpe >= mínimo

**Quando usar:**
- Para validação rigorosa
- Quando testou muitas estratégias

#### 3.3 Full Validation Filter
**Tipo:** `FilterType.FULL_VALIDATION`

**O que faz:**
- Executa validação completa (CPCV + DSR + Filtros)
- Integra todos os métodos de validação

**Critério de Passagem:**
- Passa em CPCV
- Passa em DSR
- Atende requisito de trades por semana
- Todos os outros filtros

**Quando usar:**
- Validação final antes de produção
- Para estratégias elite

## Ordem de Aplicação

Os filtros são aplicados na seguinte ordem (quando configurados):

1. **Physics Filters** (Hurst, Entropia) - Primeiro, são mais rápidos
2. **Performance Filters** (Trades, Sharpe, Drawdown, Win Rate) - Segundo
3. **Validation Filters** (CPCV, DSR, Full) - Por último, são mais lentos

## Configuração Padrão

```python
filter_config = {
    'use_physics': True,  # Aplica filtros de física
    'min_trades': 10,  # Mínimo de trades
    'min_trades_per_week': 1.0,  # Requisito do usuário
    'min_sharpe': 0.5,  # Sharpe mínimo
    'max_drawdown': 0.5,  # Drawdown máximo (50%)
    'min_win_rate': 0.3  # Win rate mínimo (30%)
}
```

## Uso no Sistema

### Durante Evolução Genética

Os filtros são aplicados automaticamente durante a evolução:

```python
config = EvolutionConfig(
    use_filters=True,
    filter_config={
        'use_physics': True,
        'min_trades': 10,
        'min_trades_per_week': 1.0,
        'min_sharpe': 0.5
    }
)
```

### Validação Manual

```python
from CryptoQuant.evolution import FilterChain, FilterType

chain = FilterChain()
chain.add_filter(FilterType.PHYSICS_HURST)
chain.add_filter(FilterType.MIN_TRADES_PER_WEEK, {'min_trades_per_week': 1.0})
chain.add_filter(FilterType.MIN_SHARPE, {'min_sharpe': 0.5})

results = chain.apply(strategy_func, data, prices, timestamps)
```

## In-Sample vs Out-of-Sample

### Durante Evolução

- **In-Sample (Treino)**: Dados usados para evolução (70% dos dados)
  - Fitness calculado aqui
  - Estratégias evoluem baseadas nesses dados
  
- **Out-of-Sample (Teste)**: Dados não vistos durante evolução (30% dos dados)
  - Melhor estratégia é avaliada aqui a cada geração
  - Verifica se estratégia generaliza

### Após Evolução

- **Validação Completa**: Usa dados de treino para CPCV/DSR
- **Monte Carlo**: Testa em múltiplos cenários gerados

## Monte Carlo Simulation

### O que faz

- Gera múltiplos cenários de mercado (variações de tendência, volatilidade, ruído)
- Testa estratégia em cada cenário
- Calcula estatísticas de robustez

### Critérios

- **Pass Rate**: % de cenários onde Sharpe > 0.5
- **Robustez**: Pass rate >= 70% E Sharpe médio >= 0.5

### Quando usar

- Para estratégias que passaram em validação
- Antes de produção
- Para avaliar robustez sob diferentes condições de mercado

## Resumo dos Filtros

| Filtro | Tipo | Critério | Padrão |
|--------|------|----------|--------|
| Hurst | Physics | Regime != random_walk | Sempre |
| Entropia | Physics | Entropia > 0.2 | Sempre |
| Min Trades | Performance | Trades >= 10 | 10 |
| Trades/Semana | Performance | >= 1.0 | 1.0 |
| Min Sharpe | Performance | Sharpe >= 0.5 | 0.5 |
| Max Drawdown | Performance | DD <= 50% | 0.5 |
| Min Win Rate | Performance | WR >= 30% | 0.3 |
| CPCV | Validation | 3+ splits, Sharpe > 0 | - |
| DSR | Validation | DSR > 0, Conf >= 95% | - |
| Full Validation | Validation | Todos acima | - |
| Monte Carlo | Robustez | Pass rate >= 70% | - |

## Recomendações

1. **Durante Evolução**: Use filtros básicos (Physics + Min Trades + Min Sharpe)
2. **Após Evolução**: Aplique validação completa (CPCV + DSR)
3. **Antes de Produção**: Execute Monte Carlo para robustez
4. **Sempre**: Verifique out-of-sample performance
