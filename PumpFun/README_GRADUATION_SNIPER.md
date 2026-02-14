# 🎯 Graduation Sniper V1 - Documentação

## Visão Geral

O **Graduation Sniper V1** é um sistema refatorado que foca exclusivamente na **Zona de Graduação** da Pump.fun (Market Cap entre $40k e $60k), onde a probabilidade de rug pull diminui e a volatilidade pré-Raydium aumenta.

## Arquitetura

### Producer-Consumer Pattern

O sistema utiliza uma arquitetura de fila assíncrona para garantir alta performance:

- **Worker 1 (Listener)**: Escuta o WebSocket da Helius, filtra logs brutos e coloca eventos relevantes na fila
- **Worker 2 (Processor)**: Consome a fila, faz chamadas de API, cálculos de Score e salva em disco
- **Heartbeat**: Monitora a saúde do sistema e reinicia conexões quando necessário

### Fluxo de Dados

```
WebSocket (Helius) → Listener Worker → Queue → Processor Worker → Análise → Persistência/Telegram
```

## Configuração

### Variáveis de Ambiente

Crie um arquivo `.env` ou configure as seguintes variáveis:

```bash
HELIUS_API_KEY=seu_api_key_aqui
TELEGRAM_BOT_TOKEN=seu_bot_token_aqui  # Opcional
TELEGRAM_CHAT_ID=seu_chat_id_aqui      # Opcional
```

### Arquivos CSV Necessários

O sistema espera os seguintes arquivos (podem estar vazios):

- `blacklist_devs.csv` - Coluna: `dev_wallet`
- `whitelist_devs.csv` - Coluna: `dev_wallet`
- `training_dataset.csv` - Criado automaticamente
- `live_watchlist.csv` - Criado automaticamente

## Funcionalidades Principais

### 1. Filtragem Inteligente

- **Filtro de Entrada**: Só analisa tokens que:
  - Movimentaram > 1 SOL nos últimos 5 minutos, OU
  - Já estão na `live_watchlist.csv`
- **Zona de Graduação**: Foco em Market Cap entre $40k e $60k
- **Cache de Market Cap**: Consulta DexScreener apenas a cada 60 segundos por token

### 2. Scoring Engine 2.0

O sistema calcula um score de 0-100 baseado em:

- **Saldo do Dev**: Carteiras com saldo > 5 SOL recebem bônus
- **Histórico**: Carteiras com 50-2000 transações são preferidas
- **Velocity**: Número de compras únicas no último minuto
- **Whale Presence**: Detecta compras > 2% do supply
- **Dev Action**: Se Dev vendeu > 50% da posição → Score = 0 (rug pull risk)

### 3. Integração Telegram

- **Anti-Spam**: Não envia o mesmo alerta mais de uma vez a cada 10 minutos
- **Formatação**: Mensagens formatadas com links para DexScreener, GMGN e Pump.fun
- **Configuração**: Use variáveis de ambiente ou configure no código

### 4. Persistência

- **Dataset de Treino**: Salva todas as análises em `training_dataset.csv` com colunas:
  - `timestamp`, `mint`, `dev_wallet`, `balance`, `tx_count`, `score`
  - `market_cap`, `volume_5m_sol`, `buy_pressure_1m`
  - `whale_presence`, `dev_sold_pct`, `motivos`
- **Watchlist**: Atualiza `live_watchlist.csv` em tempo real
  - Remove tokens que caíram abaixo de $30k Market Cap

### 5. Watchdog e Reconexão

- **Watchdog**: Reinicia conexão se ficar 60s sem dados úteis
- **Exponential Backoff**: Espera 2s, 4s, 8s, 16s... até 64s antes de reconectar
- **Logging**: Todas as operações são logadas em `sentinel.log`

## Uso

### Execução Básica

```bash
cd PumpFun
python RealTime_Sentinel.py
```

### Monitoramento

O sistema exibe métricas em tempo real:

```
💓 Uptime: 3600s | Logs: 1234 | Queue: 5 | Processed: 1200 | Dataset: 45.2KB | 🟢 OK
```

### Logs

Verifique o arquivo `sentinel.log` para detalhes completos:

```bash
tail -f sentinel.log
```

## Parâmetros Ajustáveis

No código, você pode ajustar:

```python
MIN_BUY_AMOUNT_SOL = 0.1          # Mínimo para considerar compra relevante
MIN_VOLUME_5MIN_SOL = 1.0          # Volume mínimo para entrar na análise
GRADUATION_ZONE_MIN = 40000        # $40k USD
GRADUATION_ZONE_MAX = 60000        # $60k USD
MARKET_CAP_CACHE_TTL = 60          # Cache de Market Cap (segundos)
TELEGRAM_ANTI_SPAM_TTL = 600       # Anti-spam Telegram (10 minutos)
WATCHDOG_TIMEOUT = 60              # Timeout do watchdog (segundos)
```

## Troubleshooting

### Erro de Permissão

Se você ver `PERMISSÃO NEGADA`, certifique-se de:
- Fechar o Excel/arquivo CSV se estiver aberto
- Verificar permissões da pasta
- Executar como administrador se necessário

### WebSocket Desconectando

- Verifique sua conexão com a internet
- Confirme que a API key da Helius está correta
- O sistema tentará reconectar automaticamente com exponential backoff

### Fila Cheia

Se você ver `⚠️ Fila cheia!`, o processor está mais lento que o listener:
- Considere aumentar `maxsize` da fila
- Verifique se há muitas chamadas de API bloqueantes
- Considere adicionar mais workers de processamento

## Melhorias Futuras

- [ ] Estimativa mais precisa de Market Cap virtual baseada na curva de bonding
- [ ] Suporte a múltiplos workers de processamento
- [ ] Dashboard web para monitoramento
- [ ] Integração com mais fontes de dados (GMGN API, etc.)
- [ ] Machine Learning para melhorar scoring

## Suporte

Para questões ou melhorias, consulte os logs e ajuste os parâmetros conforme necessário.
