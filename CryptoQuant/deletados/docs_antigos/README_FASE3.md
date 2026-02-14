# Fase 3: Validação Estatística Avançada - Implementação Completa

## Visão Geral

A Fase 3 implementa métodos rigorosos de validação estatística para garantir que estratégias geradas pelo motor genético sejam robustas e não sejam resultado de overfitting ou sorte. Todos os métodos seguem as melhores práticas descritas em "Advances in Financial Machine Learning" por Marcos Lopez de Prado.

## Componentes Implementados

### 1. Combinatorial Purged Cross-Validation (CPCV)
**Arquivo:** `validation/cpcv.py`

**O que faz:**
- Divide dados em múltiplos grupos
- Gera todas as combinações possíveis de splits treino/teste
- Aplica **purging** (remove dados próximos ao início do teste)
- Aplica **embargo** (remove dados próximos ao fim do teste)
- Produz distribuição de resultados, não apenas um único valor

**Vantagens sobre Walk-Forward tradicional:**
- Não descarta dados valiosos
- Múltiplos caminhos de teste independentes
- Evita look-ahead bias através de purging/embargo
- Distribuição permite análise de cauda inferior

**Funções principais:**
- `generate_cpcv_splits()`: Gera todas as combinações de splits
- `run_cpcv_validation()`: Executa validação CPCV completa

### 2. Deflated Sharpe Ratio (DSR)
**Arquivo:** `validation/dsr.py`

**O que faz:**
- Ajusta Sharpe Ratio para compensar viés de seleção (multiple testing)
- Considera não-normalidade dos retornos (skewness, kurtosis)
- Calcula probabilidade de que Sharpe observado seja devido à sorte
- Retorna nível de confiança (probabilidade de habilidade)

**Fórmula:**
```
DSR = Sharpe_observado - E[max(Sharpe_ruído)]
```

Onde `E[max(Sharpe_ruído)]` aumenta com o número de testes realizados.

**Funções principais:**
- `calculate_dsr()`: Calcula DSR e p-value
- `calculate_dsr_from_returns()`: Calcula DSR diretamente de retornos
- `validate_strategy_with_dsr()`: Valida estratégia com critérios mínimos

### 3. Filtro de Trades por Semana
**Requisito do usuário:** Mínimo 1 trade por semana por estratégia

**Implementação:**
- Integrado em `run_cpcv_validation()` e `evaluate_strategy_fitness()`
- Calcula duração do período de teste em semanas
- Verifica se `num_trades / duration_weeks >= min_trades_per_week`
- Rejeita estratégias que não atendem o requisito

### 4. Validação Completa Integrada
**Arquivo:** `validation/validator.py`

**Função principal:** `validate_strategy()`

Integra todos os métodos:
1. Executa CPCV
2. Calcula DSR baseado nos resultados do CPCV
3. Verifica requisito de trades por semana
4. Retorna resultado consolidado

**Critérios de aprovação:**
- CPCV: Pelo menos 3 splits válidos, Sharpe médio > 0, cauda inferior > -0.5
- DSR: DSR > 0, confiança >= 95%, Sharpe >= mínimo
- Trades: Trades por semana >= 1.0

## Integração com Sistema Existente

### Atualização de `evaluate_strategy_fitness()`
**Arquivo:** `simulation/backtester.py`

Adicionado parâmetro `min_trades_per_week` e cálculo de trades por semana baseado em timestamps.

### Nova Função: `evaluate_strategy_fitness_with_validation()`
**Arquivo:** `simulation/fitness_with_validation.py`

Função de fitness que pode usar validação completa (mais lenta, mas mais rigorosa) ou validação rápida.

## Como Usar

### Exemplo Básico

```python
from CryptoQuant.validation import validate_strategy
from CryptoQuant.genome import compile_to_numba

# Compila estratégia GP
strategy_func = compile_to_numba(individual, pset)

# Valida estratégia
results = validate_strategy(
    strategy_func=strategy_func,
    data=data,
    prices=prices,
    timestamps=timestamps,  # Necessário para calcular trades/semana
    fees=0.001,
    num_tests=100,  # Número de estratégias testadas (para DSR)
    min_trades_per_week=1.0,  # Requisito do usuário
    min_sharpe=0.5,
    min_confidence=0.95
)

if results['passed']:
    print("Estratégia APROVADA!")
    print(results['summary'])
else:
    print("Estratégia REPROVADA")
```

### Exemplo Completo

Execute:
```bash
python CryptoQuant/example_validation.py
```

## Estrutura de Resultados

A função `validate_strategy()` retorna:

```python
{
    'cpcv_results': {
        'sharpe_ratios': [lista de Sharpes de cada split],
        'mean_sharpe': float,
        'std_sharpe': float,
        'min_sharpe': float,
        'passed': bool,
        'num_splits': int,
        'trades_per_week': float,
        'num_trades_list': [lista de trades por split]
    },
    'dsr_results': {
        'dsr': float,
        'p_value': float,
        'confidence': float,
        'passed_validation': bool
    },
    'passed': bool,  # Passou em TODOS os testes
    'trades_per_week_ok': bool,
    'summary': str  # Resumo textual completo
}
```

## Requisitos Técnicos

- **Pandas**: Já incluído em `requirements.txt` (usado para manipulação de timestamps)
- **Scipy**: Já incluído (usado para cálculos estatísticos no DSR)
- **NumPy**: Já incluído

## Próximos Passos

1. **Fase 4**: Otimização de Portfólio (HRP, RMT)
2. **Fase 5**: Operação em Produção (APIs, execução, monitoramento)

## Referências

- Lopez de Prado, M. (2018). Advances in Financial Machine Learning
- Lopez de Prado, M. (2016). The Sharpe Ratio Efficient Frontier
