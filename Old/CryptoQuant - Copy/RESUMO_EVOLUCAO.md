# Resumo: Sistema Completo de Evolução Genética

## Respostas às Suas Perguntas

### 1. Estamos rodando in-sample e out-of-sample?

**SIM!** O sistema agora implementa separação completa:

- **In-Sample (Treino)**: 70% dos dados (configurável)
  - Usado para evolução genética
  - Fitness calculado aqui
  - Estratégias evoluem baseadas nesses dados

- **Out-of-Sample (Teste)**: 30% dos dados
  - **NUNCA** visto durante evolução
  - Melhor estratégia é avaliada aqui a cada geração
  - Verifica se estratégia generaliza para dados não vistos

**Como funciona:**
```python
config = EvolutionConfig(
    train_split=0.7,  # 70% treino, 30% teste
    use_out_of_sample=True  # Avalia em dados não vistos
)
```

### 2. Como rodar inúmeras gerações até conseguir um portfólio bom?

**Use o `GeneticEvolver` com configuração adequada:**

```python
from CryptoQuant.evolution import GeneticEvolver, EvolutionConfig

config = EvolutionConfig(
    population_size=100,  # População maior = mais diversidade
    n_generations=200,  # Muitas gerações
    target_fitness=2.0,  # Fitness alvo (Sharpe)
    max_generations_without_improvement=20,  # Para quando estagnar
    use_out_of_sample=True,  # Verifica generalização
    use_filters=True,  # Aplica filtros
    validate_best=True,  # Valida melhor estratégia
    use_monte_carlo=True  # Testa robustez
)

evolver = GeneticEvolver(config)
result = evolver.evolve(data, prices, timestamps)

# Verifica se passou em tudo
if (result.best_test_fitness > 0.5 and 
    result.validation_results['passed'] and
    result.monte_carlo_results['robust']):
    print("Portfólio BOM encontrado!")
```

**Critérios de Parada:**
- Fitness alvo atingido
- Sem melhoria por N gerações
- Número máximo de gerações

### 3. Quais são meus filtros?

**Todos os filtros disponíveis:**

#### Filtros de Física (Sempre Ativos)
1. **Hurst Exponent**: Rejeita random walk
2. **Shannon Entropy**: Rejeita herding behavior

#### Filtros de Performance
3. **Min Trades**: Mínimo 10 trades (configurável)
4. **Min Trades/Semana**: **Mínimo 1.0** (seu requisito)
5. **Min Sharpe**: Mínimo 0.5 (configurável)
6. **Max Drawdown**: Máximo 50% (configurável)
7. **Min Win Rate**: Mínimo 30% (configurável)

#### Filtros de Validação
8. **CPCV**: Combinatorial Purged Cross-Validation
9. **DSR**: Deflated Sharpe Ratio
10. **Full Validation**: CPCV + DSR + Tudo

#### Robustez
11. **Monte Carlo**: Testa em múltiplos cenários

**Documentação completa:** Veja `FILTROS_DOCUMENTACAO.md`

### 4. Estamos fazendo Monte Carlo?

**SIM!** Agora implementado:

```python
config = EvolutionConfig(
    use_monte_carlo=True,
    monte_carlo_simulations=100  # 100 cenários diferentes
)
```

**O que faz:**
- Gera 100 cenários de mercado (variações de tendência, volatilidade, ruído)
- Testa estratégia em cada cenário
- Calcula taxa de passagem (% de cenários onde Sharpe > 0.5)
- Estratégia é robusta se pass_rate >= 70% E Sharpe médio >= 0.5

## Exemplo Completo

Execute:
```bash
python CryptoQuant/example_full_evolution.py
```

Este exemplo mostra:
- ✅ Separação in-sample/out-of-sample
- ✅ Múltiplas gerações (até encontrar estratégia boa)
- ✅ Todos os filtros aplicados
- ✅ Monte Carlo para robustez
- ✅ Validação completa

## Fluxo Completo

```
1. Dados → Divide 70/30 (treino/teste)
2. Evolução → Usa apenas dados de TREINO
3. A cada geração → Avalia melhor em dados de TESTE (out-of-sample)
4. Filtros → Aplicados durante evolução
5. Após evolução → Validação completa (CPCV + DSR)
6. Monte Carlo → Testa robustez em múltiplos cenários
7. Resultado → Estratégia aprovada ou continua evolução
```

## Configuração Recomendada para Produção

```python
config = EvolutionConfig(
    # População grande para diversidade
    population_size=200,
    
    # Muitas gerações
    n_generations=100,
    
    # Critérios rigorosos
    target_fitness=2.0,  # Sharpe alvo
    max_generations_without_improvement=15,
    
    # Separação de dados
    train_split=0.7,
    use_out_of_sample=True,  # CRÍTICO
    
    # Filtros rigorosos
    use_filters=True,
    filter_config={
        'use_physics': True,
        'min_trades': 20,
        'min_trades_per_week': 1.0,  # Seu requisito
        'min_sharpe': 1.0,  # Mais rigoroso
        'max_drawdown': 0.3  # 30% máximo
    },
    
    # Validação completa
    validate_best=True,
    validation_config={
        'num_tests': 100,
        'min_trades_per_week': 1.0,
        'min_sharpe': 1.0,
        'min_confidence': 0.95
    },
    
    # Monte Carlo robusto
    use_monte_carlo=True,
    monte_carlo_simulations=200
)
```

## Status

✅ **In-Sample/Out-of-Sample**: Implementado
✅ **Múltiplas Gerações**: Implementado com critérios de parada
✅ **Filtros**: 11 filtros documentados e implementados
✅ **Monte Carlo**: Implementado e integrado

**Pronto para uso!**
