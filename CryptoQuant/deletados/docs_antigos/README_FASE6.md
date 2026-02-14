# Fase 6: Workflow & Interface Visual - Implementação Completa

## Visão Geral

A Fase 6 transforma os módulos isolados em uma **Plataforma de Trabalho** completa, similar ao StrategyQuant, rodando no navegador via Streamlit.

## Componentes Implementados

### 1. Strategy Miner
**Arquivo:** `workflow/miner.py`

**Classe:** `StrategyMiner`**

**O que faz:**
- Executa mineração contínua de estratégias
- Implementa funil estrito de validação
- Salva estratégias aprovadas no Databank
- Roda em thread separada (não trava UI)

**Funil Estrito:**
1. **In-Sample (Treino)**: Evolução genética
2. **Out-of-Sample (Teste)**: Verifica generalização
3. **Monte Carlo**: Testa robustez em múltiplos cenários
4. **Validação Estatística**: CPCV + DSR
5. **Salva no Databank**: Se passou em tudo

**Configuração:**
```python
config = MiningConfig(
    data=data_dict,
    prices=prices_array,
    population_size=100,
    n_generations=50,
    min_trades_per_week=1.0,  # Seu requisito
    use_monte_carlo=True,
    validate_best=True
)

miner = StrategyMiner(config)
miner.start_mining()  # Roda em thread separada
```

### 2. Strategy Databank
**Arquivo:** `workflow/databank.py`

**Classe:** `StrategyDatabank`

**O que faz:**
- Armazena estratégias aprovadas
- Metadados em Parquet (rápido para análise)
- Funções compiladas em Pickle
- Registros completos em JSON

**Estrutura:**
```
data/databank/
├── strategies/          # Funções compiladas (.pkl)
│   ├── STRAT_20260126_123456_abc123.pkl
│   └── ...
├── metadata.parquet     # Metadados (métricas)
└── STRAT_*_record.json  # Registros completos
```

**Funcionalidades:**
- `save_strategy()`: Salva estratégia aprovada
- `load_strategy()`: Carrega função compilada
- `get_metadata()`: Retorna DataFrame com todas as estratégias
- `get_best_strategies()`: Filtra e ordena melhores estratégias
- `delete_strategy()`: Remove estratégia

### 3. Interface Visual (Streamlit)
**Arquivo:** `app.py`

**Aba 1: Configuração**
- Upload de CSV ou dados sintéticos
- Seleção de timeframe
- Configuração de filtros (trades, Sharpe, física)
- Configuração genética (população, gerações)
- Configuração de validação (CPCV, DSR, Monte Carlo)

**Aba 2: Mineração**
- Botão Start/Stop
- Log em tempo real com estatísticas
- Gráfico de dispersão (Retorno vs Drawdown)
- Tabela de estratégias salvas

**Aba 3: Portfólio**
- Seleção de estratégias do databank
- Filtros (Sharpe, trades, drawdown)
- Otimização HRP + RMT
- Visualização de alocação
- Equity Curve do portfólio

## Como Usar

### 1. Instalar Dependências

```bash
pip install streamlit plotly
# Ou
pip install -r requirements.txt
```

### 2. Executar Interface

```bash
# Do diretório CryptoQuant
streamlit run app.py

# Ou do diretório pai
streamlit run CryptoQuant/app.py
```

A interface abrirá automaticamente no navegador (geralmente `http://localhost:8501`).

### 3. Fluxo de Trabalho

1. **Configuração:**
   - Carregue dados (CSV ou sintéticos)
   - Configure filtros e parâmetros genéticos
   - Clique em "Salvar Configuração"

2. **Mineração:**
   - Clique em "Iniciar Mineração"
   - Acompanhe estatísticas em tempo real
   - Estratégias aprovadas são salvas automaticamente

3. **Portfólio:**
   - Selecione estratégias do databank
   - Otimize portfólio (HRP + RMT)
   - Visualize equity curve

## Estrutura de Dados

### StrategyRecord
```python
StrategyRecord(
    strategy_id: str,
    timestamp: datetime,
    tree_repr: str,  # Representação da árvore GP
    metrics: Dict[str, float],  # Sharpe, return, drawdown, etc.
    validation_results: Dict,  # CPCV + DSR
    monte_carlo_results: Dict,  # Robustez
    filter_results: List,  # Resultados dos filtros
    config: Dict  # Configuração usada
)
```

## Recursos da Interface

### Gráficos Interativos (Plotly)
- **Scatter Plot**: Retorno vs Drawdown (tamanho = Sharpe)
- **Equity Curve**: Curva de capital do portfólio
- **Colorização**: Por Sharpe Ratio (escala Viridis)

### Atualização em Tempo Real
- Auto-refresh quando mineração está ativa
- Estatísticas atualizadas a cada 2 segundos
- Notificações quando estratégia é encontrada

### Thread Safety
- Mineração roda em thread separada
- Não trava a interface
- Lock para acesso seguro aos dados

## Exemplo de Uso Programático

```python
from CryptoQuant.workflow import StrategyMiner, MiningConfig

# Configura mineração
config = MiningConfig(
    data=data,
    prices=prices,
    population_size=50,
    n_generations=20,
    min_trades_per_week=1.0
)

# Cria miner
miner = StrategyMiner(config)

# Callback quando estratégia é encontrada
def on_found(record):
    print(f"Estratégia aprovada: {record.strategy_id}")

miner.on_strategy_found = on_found

# Inicia mineração
miner.start_mining()

# Aguarda...
time.sleep(60)

# Para mineração
miner.stop_mining()

# Verifica estatísticas
stats = miner.get_stats()
print(f"Geradas: {stats['total_generated']}, Salvas: {stats['saved']}")
```

## Próximos Passos

- **Persistência de Estado**: Salvar configurações entre sessões
- **Backtesting Histórico**: Testar portfólio em dados históricos
- **Exportação**: Exportar estratégias para outros formatos
- **Notificações**: Integração com Telegram/Email
- **Dashboard Avançado**: Mais métricas e visualizações

## Status

✅ **Fase 6 Completa!**

A plataforma está pronta para uso. Execute `streamlit run app.py` e comece a minerar estratégias!
