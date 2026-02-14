# Fase 5: Operação em Produção - Implementação Completa

## Visão Geral

A Fase 5 implementa o sistema completo de operação em produção, incluindo execução de estratégias, monitoramento em tempo real, sistema de alertas e gerenciamento de portfólio.

## Componentes Implementados

### 1. Strategy Executor
**Arquivo:** `production/executor.py`

**O que faz:**
- Executa sinais de estratégias
- Cria e gerencia ordens (buy/sell)
- Rastreia posições abertas
- Calcula P&L realizado e não realizado

**Classes principais:**
- `StrategyExecutor`: Executor principal
- `Order`: Representa uma ordem
- `Position`: Representa uma posição aberta
- `OrderStatus`: Enum de status de ordem

**Funcionalidades:**
- Execução de sinais com cálculo automático de quantidade
- Preenchimento de ordens (simulado ou real)
- Tracking de posições com atualização de P&L
- Limites de tamanho de posição
- Slippage e fees configuráveis

### 2. Performance Monitor
**Arquivo:** `production/monitor.py`

**O que faz:**
- Monitora performance de estratégias em tempo real
- Calcula métricas (Sharpe, drawdown, win rate)
- Gera alertas baseados em condições
- Mantém histórico de métricas

**Classes principais:**
- `PerformanceMonitor`: Monitor principal
- `MetricTracker`: Rastreia métricas ao longo do tempo
- `MetricSnapshot`: Snapshot de métricas em um momento

**Funcionalidades:**
- Tracking de retornos por estratégia
- Cálculo de métricas em tempo real
- Verificação automática de condições (drawdown, Sharpe, volatilidade)
- Histórico de snapshots
- Janelas móveis para cálculos

### 3. Alert System
**Arquivo:** `production/alerts.py`

**O que faz:**
- Sistema de alertas multi-nível
- Handlers customizáveis
- Histórico de alertas
- Estatísticas de alertas

**Classes principais:**
- `AlertManager`: Gerenciador de alertas
- `Alert`: Representa um alerta
- `AlertLevel`: Níveis (INFO, WARNING, ERROR, CRITICAL)

**Funcionalidades:**
- Alertas por nível de severidade
- Handlers customizáveis (console, Telegram, email, etc.)
- Histórico de alertas
- Estatísticas de alertas
- Função helper para console handler

### 4. Portfolio Manager
**Arquivo:** `production/manager.py`

**O que faz:**
- Integra executor, monitor e alertas
- Gerencia múltiplas estratégias
- Executa ciclos de operação
- Fornece resumo completo do portfólio

**Classe principal:**
- `PortfolioManager`: Gerenciador principal

**Funcionalidades:**
- Registro de estratégias
- Alocação de capital por estratégia
- Processamento de sinais de todas as estratégias
- Atualização de preços
- Verificação automática de condições
- Resumo completo do portfólio

## Como Usar

### Exemplo Básico

```python
from CryptoQuant.production import PortfolioManager
from CryptoQuant.genome import compile_to_numba

# Cria gerenciador
manager = PortfolioManager(
    total_capital=100000.0,
    max_position_size=0.1,  # 10% por posição
    slippage=0.001,
    fees=0.001
)

# Registra estratégia
manager.register_strategy(
    strategy_id="Strategy_1",
    strategy_func=strategy_func,  # Função compilada da estratégia
    symbol="BTC/USD",
    capital=50000.0
)

# Executa ciclo de operação
summary = manager.run_cycle(
    data=market_data,  # Dados de mercado
    prices={"BTC/USD": 50000.0},  # Preços atuais
    timestamp=datetime.now()
)

# Acessa resumo
print(f"P&L total: ${summary['total_pnl']:,.2f}")
print(f"Posições: {summary['num_positions']}")
```

### Exemplo Completo

Execute:
```bash
python CryptoQuant/example_production.py
```

## Estrutura de Dados

### Order
```python
Order(
    strategy_id: str,
    symbol: str,
    side: str,  # 'buy' ou 'sell'
    quantity: float,
    price: Optional[float],
    status: OrderStatus,
    filled_quantity: float,
    filled_price: Optional[float]
)
```

### Position
```python
Position(
    strategy_id: str,
    symbol: str,
    quantity: float,
    entry_price: float,
    current_price: Optional[float],
    unrealized_pnl: float
)
```

### Portfolio Summary
```python
{
    'total_capital': float,
    'capital_used': float,
    'capital_available': float,
    'total_pnl': float,
    'total_return_pct': float,
    'num_strategies': int,
    'num_positions': int,
    'positions': List[Dict],
    'performance': Dict,
    'alert_stats': Dict
}
```

## Fluxo de Operação

1. **Registro de Estratégias**: Registra estratégias validadas com alocação de capital
2. **Atualização de Preços**: Atualiza preços atuais dos ativos
3. **Processamento de Sinais**: Cada estratégia gera sinal baseado em dados de mercado
4. **Execução de Ordens**: Sinais são convertidos em ordens e executados
5. **Tracking de Posições**: Posições são rastreadas com P&L atualizado
6. **Monitoramento**: Métricas são calculadas e condições verificadas
7. **Alertas**: Alertas são gerados quando condições são atendidas
8. **Resumo**: Resumo completo é gerado para análise

## Integração com Sistema Existente

### Fluxo Completo

1. **Fase 1-2**: Gera estratégias usando GP
2. **Fase 3**: Valida estratégias (CPCV + DSR)
3. **Fase 4**: Otimiza portfólio (HRP + RMT)
4. **Fase 5**: Operação em produção ← **AQUI**

### Exemplo de Integração

```python
# 1. Estratégias validadas (da Fase 3)
validated_strategies = [...]  # Lista de estratégias validadas

# 2. Otimização de portfólio (da Fase 4)
portfolio_weights = optimize_strategies_portfolio(...)

# 3. Operação em produção (Fase 5)
manager = PortfolioManager(total_capital=100000.0)

for strategy, weight in zip(validated_strategies, portfolio_weights):
    manager.register_strategy(
        strategy_id=strategy.id,
        strategy_func=strategy.func,
        symbol=strategy.symbol,
        capital=total_capital * weight
    )

# Loop de operação
while True:
    data = fetch_market_data()
    prices = fetch_current_prices()
    summary = manager.run_cycle(data, prices)
    time.sleep(60)  # Aguarda 1 minuto
```

## Extensões Futuras

- **Integração com Brokers**: Conectar com APIs reais de exchanges
- **Telegram/Email Alerts**: Handlers para notificações externas
- **Database Persistence**: Salvar histórico de ordens e métricas
- **Web Dashboard**: Interface web para monitoramento
- **Risk Management**: Stop loss, take profit automáticos
- **Backtesting Integration**: Integração com backtesting histórico

## Próximos Passos

- Integração com APIs reais de exchanges
- Sistema de persistência de dados
- Dashboard web para monitoramento
- Otimizações de performance

## Status

✅ **Fase 5 Completa!**

O sistema está pronto para operação em produção (simulada). Para operação real, é necessário:
1. Integração com APIs de exchanges
2. Sistema de persistência
3. Testes extensivos
4. Monitoramento adicional
