# 🌊 Econofísica Trading System

Sistema de robôs de trading para criptomoedas na Bybit, baseado em modelos da **econofísica**:
- Filtro de Kalman para estimativa de preço justo
- Expoente de Hurst para detecção de regime de mercado
- Entropia de Shannon para medir aleatoriedade do mercado

## Estrutura do Projeto

```
Econofisica/
├── backend/
│   ├── api/
│   │   ├── app.py                    # FastAPI principal
│   │   ├── routes/
│   │   │   ├── robots.py             # CRUD + controle de robôs
│   │   │   ├── data.py               # Dados de mercado (Bybit)
│   │   │   ├── backtest.py           # Motor de backtest
│   │   │   └── ws.py                 # WebSocket em tempo real
│   │   └── websocket/
│   │       └── manager.py            # Gerenciador de conexões WS
│   ├── core/
│   │   ├── strategies/
│   │   │   ├── base.py               # Classe base + utilitários (Kalman, Hurst, Entropia)
│   │   │   ├── kalman_fair.py        # Estratégia: Preço Justo via Kalman
│   │   │   ├── regime_filter.py      # Estratégia: Filtro de Regime
│   │   │   └── combined.py           # Estratégia: Regime + Kalman combinados
│   │   ├── execution/
│   │   │   ├── bybit_client.py       # Cliente API Bybit
│   │   │   └── paper_executor.py     # Simulador de paper trade
│   │   ├── risk/
│   │   │   └── manager.py            # Gerenciamento de risco
│   │   └── robot_runner.py           # Loop de execução assíncrono
│   ├── database/
│   │   ├── db.py                     # Configuração SQLAlchemy async
│   │   └── models.py                 # Tabelas: robots, trades, logs, market_data
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.js                    # Roteamento principal
│   │   ├── store/useStore.js         # Estado global (Zustand)
│   │   ├── services/api.js           # Cliente HTTP + WebSocket
│   │   ├── components/
│   │   │   ├── Layout/Sidebar.js     # Navegação lateral
│   │   │   ├── Layout/Header.js      # Cabeçalho com ticker BTC
│   │   │   ├── Charts/PriceChart.js  # Candlestick (lightweight-charts)
│   │   │   └── Charts/EquityCurve.js # Equity curve (Recharts)
│   │   └── pages/
│   │       ├── Dashboard.js          # Visão geral de todos os robôs
│   │       ├── Robots.js             # Listagem e criação de robôs
│   │       ├── RobotDetail.js        # Detalhe: gráfico, trades, logs
│   │       ├── Backtest.js           # Interface de backtest
│   │       └── Settings.js           # Configurações e guia de estratégias
│   └── package.json
├── start_backend.bat
├── start_frontend.bat
└── README.md
```

## Instalação e Execução

### Pré-requisitos
- Python 3.11+
- Node.js 18+
- Conta Bybit (opcional para paper trade)

### Backend

```bash
# Na pasta Econofisica/
python -m venv .venv
.venv\Scripts\activate       # Windows
# source .venv/bin/activate  # Linux/Mac

pip install -r backend/requirements.txt

# Rodar o servidor
python -m uvicorn backend.api.app:app --port 8001 --reload
```

Documentação automática: http://localhost:8001/docs

### Frontend

```bash
cd frontend
npm install
npm start
```

Acesse: http://localhost:3000

### Modo rápido (Windows)
1. Abra `start_backend.bat` (instala e inicia o backend)
2. Abra `start_frontend.bat` (instala e inicia o frontend)

## Estratégias

### 🌊 Preço Justo por Filtro de Kalman (`kalman_fair`)

Modelo Bayesiano que estima o "preço justo" usando um filtro de Kalman 1D:
- **Compra**: preço de mercado < preço_justo − k × σ
- **Venda**: preço de mercado > preço_justo + k × σ

**Parâmetros:**
| Parâmetro | Padrão | Descrição |
|-----------|--------|-----------|
| `process_noise` (Q) | 0.001 | Velocidade de adaptação (maior = adapta mais rápido) |
| `measurement_noise` (R) | 0.1 | Ruído da observação (maior = mais suavizado) |
| `k_threshold` | 1.5 | Múltiplo do desvio para gerar sinal |
| `warmup` | 50 | Candles mínimos antes de operar |

### 🔭 Filtro de Regime (`regime_filter`)

Detecta o regime do mercado e aplica regras adequadas:

| Regime | Condição | Ação |
|--------|----------|------|
| **Trending** | H > 0.6 | Segue tendência via cruzamento de MAs |
| **Mean-Reverting** | H < 0.4 | Opera reversões com z-score |
| **Aleatório** | 0.4 ≤ H ≤ 0.6 ou entropia alta | Fica flat |

### ⚡ Combinada (`combined`)

Usa o Filtro de Regime como contexto e o Kalman para precisão:
- Regime mean-reverting → Kalman Fair Price
- Regime trending → Cruzamento de MAs
- Regime aleatório → Flat

## API Endpoints

| Método | Endpoint | Descrição |
|--------|----------|-----------|
| GET | `/api/robots/` | Lista todos os robôs |
| POST | `/api/robots/` | Cria novo robô |
| GET | `/api/robots/{id}` | Detalhes de um robô |
| POST | `/api/robots/{id}/start` | Inicia robô |
| POST | `/api/robots/{id}/stop` | Para robô |
| POST | `/api/robots/{id}/pause` | Pausa robô |
| GET | `/api/robots/{id}/trades` | Histórico de trades |
| GET | `/api/data/klines` | Candles OHLCV |
| GET | `/api/data/ticker` | Ticker atual |
| POST | `/api/backtest/run` | Executa backtest |
| WS | `/ws` | WebSocket global |
| WS | `/ws/{robot_id}` | WebSocket por robô |

## Gerenciamento de Risco

Por robô, você pode configurar:
- **Stop Loss (%)**: Fecha automaticamente a posição com perda máxima
- **Take Profit (%)**: Fecha automaticamente a posição com lucro alvo
- **Drawdown Diário Máx. (%)**: Pausa o robô se perda diária exceder o limite
- **Drawdown Total Máx. (%)**: Para permanentemente se drawdown ultrapassar limite

## Modo Paper vs Real

- **Paper Trade**: Execução simulada localmente, sem ordens reais. Capital virtual configurável.
- **Real**: Requer API Key e Secret da Bybit. Envia ordens reais para a exchange.

> ⚠️ **Aviso**: Nunca arrisque capital que não pode perder. Sempre teste em paper trade primeiro.

## Central de dados (base 5m)

Para Evolution e testes de robustez com **muitos dias** (ex.: 2 anos):

- **Só baixamos candles de 5 min** da Bybit (em chunks de 1000).
- Guardamos em SQLite (`klines_base_5m`). Timeframes 15m, 1h, 2h, 4h, 1d são obtidos por **resample** da base 5m.
- **Antes de rodar Evolution com 2 anos**: na página Evolution, use **"Baixar base 5m (2 anos)"** (ou `POST /api/data/download-base?symbol=BTCUSDT&days=730`). Depois disso, a Evolution usa a central sem rebaixar.
- **Status**: `GET /api/data/central-status?symbol=BTCUSDT` — quantos candles 5m temos.

## TensorTrade (futuro)

[TensorTrade](https://www.tensortrade.org/) é uma lib de reinforcement learning para trading. Integrá-la aqui permitiria treinar agentes RL na mesma base 5m e nos mesmos timeframes, com ambientes compatíveis com as estratégias econofísicas (Kalman, Hurst, etc.). Ficaria bom como camada opcional: estratégias rule-based (atual) + agentes RL treinados nos mesmos dados para comparação e robustez.
