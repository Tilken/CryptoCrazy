# Econofisica Trading System -- STATUS

> Atualizado em: 2026-02-20
> Leia este arquivo quando perder contexto. Reflete o estado ATUAL do projeto.

---

## Estado Atual: FUNCIONAL -- Backend + Frontend rodando

### Como iniciar
```bash
# Backend (porta 8001)
cd Econofisica
uvicorn backend.api.app:app --port 8001 --reload

# Frontend (porta 5173)
cd Econofisica/frontend
npm run dev
```

---

## Arquitetura

```
FastAPI (8001) <- Vite proxy -> React (5173)
     |
SQLite (econofisica.db) -- robos, trades, logs, TradeScoreHistory, PortfolioResults
     |
Bybit API -- klines em tempo real
```

**Modulos principais:**
- `backend/evolution/` -- Motor de evolucao (Differential Evolution) + Portfolio
- `backend/core/physics/` -- Features fisicas (Hurst, DFA, Kalman, Tsallis, PSD, GK, Autocorr...)
- `backend/core/probability/` -- TradeScorer P(win), calibracao Brier Score
- `backend/core/strategies/` -- Estrategias: kalman_fair, regime_filter (HMA), combined
- `backend/api/routes/` -- evolution.py, backtest.py, robots.py, data.py, ws.py
- `frontend/src/pages/` -- Evolution.js, Backtest.js, Robots.js, Dashboard.js
- `frontend/src/store/useStore.js` -- Zustand (estado global + polling)

---

## Genoma (32 parametros -- genome.py)

Parametros evoluidos pelo Differential Evolution:

| Grupo | Params |
|-------|--------|
| Regime | hurst_window, hurst_trend/meanrev_threshold, entropy_threshold |
| Kalman | kalman_q, kalman_r, kalman_k |
| Estrategia | trend_fast/slow_ma, meanrev_z_threshold |
| Scorer | w_hurst, w_entropy, w_kalman, w_dfa, w_vol, w_stability |
| Astro/Ocean | w_tsallis, w_lyapunov, w_psd |
| Risco | p_min_threshold, stop_loss_pct, take_profit_pct, position_size_pct |
| Flags | use_dfa, multi_scale, use_lyapunov (OFF), use_psd (ON) |
| Leverage | max_leverage (1-20x), leverage_confidence_floor (0.50-0.70) |
| **NOVO: Hull MA** | **hull_period (10-100), use_hull (0/1)** |
| **NOVO: Autocorr** | **w_autocorr (-2, 2)** |

---

## Features Fisicas (features.py)

| Feature | Origem | O que mede |
|---------|--------|-----------|
| Hurst R/S | Econofisica classica | Tendencia vs. reversao |
| Shannon Entropy | Teoria da Informacao | Previsibilidade |
| DFA Alpha | Econofisica | Hurst mais robusto (nao-estacionario) |
| Kalman deviation | Filtro estocastico | Desvio do preco justo |
| Levy tail index | Estatistica | Fat tails / eventos extremos |
| Vol regime | Multi-janela | Expansao/compressao de vol |
| Multi-scale Hurst | Fisica de escala | Robustez do regime |
| Tsallis entropy | Astrofisica/plasma | Complexidade nao-extensiva |
| Lyapunov exp. | Mecanica celeste | Caos / previsibilidade |
| PSD beta | Oceanografia/astro | Cor do ruido (branco->marrom) |
| **Garman-Klass vol** | **Quant Research** | **Vol OHLC (5-8x mais eficiente)** |
| **Autocorrelacao** | **Quant Research** | **Momentum vs mean-reversion** |
| **Realized Skewness** | **Quant Research** | **Risco de crash (cauda esquerda)** |
| **Amihud Illiquidity** | **Quant Research** | **Impacto de preco / slippage** |

---

## NOVIDADES (2026-02-20) -- Quant Research + Portfolio Fix

### 6. Fix Portfolio Timeout (CRITICO)
**Problema**: Portfolio com 15 moedas causava timeout (60s) porque baixava dados de TODAS as moedas antes de retornar HTTP.

**Solucao**: Download movido para background task (Stage 0).
- Endpoint retorna imediatamente com task_id
- Stage 0 "downloading" mostra progresso por moeda no frontend
- Frontend exibe "Baixando dados das moedas..." com status individual

### 7. Persistencia de Estrategias no Banco
**Novo modelo**: `PortfolioResultModel` em models.py
- Salva pesos, correlacao, metodo, metricas do portfolio
- Genomas de cada moeda salvos via `StrategyGenomeModel`
- Callbacks `db_save_fn` e `db_save_portfolio_fn` passados ao portfolio_engine

### 8. Hull Moving Average (HMA) -- John Hull
**Formula**: `HMA(n) = WMA(2*WMA(n/2) - WMA(n), sqrt(n))`

- Lag minimo comparado a SMA/EMA
- Integrado em `regime_filter.py` como alternativa ao SMA crossover no branch "trending"
- Genoma: `hull_period (10-100)`, `use_hull (0/1)` -- evolucao decide se usa
- Quando `use_hull >= 0.5`: HMA direction + price position gera buy/sell
- Quando `use_hull < 0.5`: SMA crossover classico (backward compatible)

### 9. Garman-Klass Volatility (OHLC)
`GK = sqrt(1/n * sum(0.5*ln(H/L)^2 - (2*ln2-1)*ln(C/O)^2))`

- 5-8x mais eficiente que close-to-close vol (Garman & Klass, 1980)
- Pre-computado uma vez por genoma
- Usa OHLC completo, nao apenas close
- **Sem novo param no genoma** -- melhora estimativa interna

### 10. Return Autocorrelation
- Positiva = momentum (trend continuation)
- Negativa = mean-reversion (reversao)
- Zero = random walk
- **Novo param**: `w_autocorr (-2, 2)` -- peso evolvido pelo DE
- Integrado no TradeScorer: ajustado por direcao da acao (buy vs sell)

### 11. Realized Skewness -- Risco de Crash
- Skew negativo = cauda esquerda gorda = risco de quedas abruptas
- **Sem novo param** -- modificador automatico de risco
- Skew < -1.0 reduz position_size em 25% (risk_mult = 0.75)

### 12. Amihud Illiquidity -- Impacto de Preco
- `ILLIQ = mean(|r_t| / volume_t)` normalizado via tanh
- **Sem novo param** -- modificador automatico de slippage
- Illiquidity > 0.7 aplica 0.1% de slippage extra por trade

---

## NOVIDADES (2026-02-19) -- Upgrade Massivo

### 1. Correcao de Convergencia (Fase 1)
**Problema**: Top 5 genomas identicos, apenas 14 trades em 2 anos.

**Solucoes implementadas:**
- **Penalidade quadratica de trades**: `max(0, 1 - n_trades/50)^2` com peso 0.20
- **Hard floor**: n_trades < 10 -> fitness = -1.0
- **Fitness sharing**: arquivo de populacao (50 membros), penaliza genomas proximos
- **DE params agressivos**: mutation=(0.7, 1.5), recombination=0.9, strategy='randtobest1bin', tol=0.0
- **Seed aleatorio**: cada run gera seed diferente (nao mais seed=42 fixo)
- **Trades SHORT**: sell sem posicao -> abre short; buy com short -> fecha short

### 2. Rolling Walk-Forward (Fase 2)
**Modulo**: `backend/evolution/walk_forward.py`

- Configuravel: 1 a 10 janelas de teste
- Agregacao: mean (balanced), min (conservador), median (robusto)
- Janelas OOS nao se sobrepoem entre si
- Integrado no engine.py e API (campo `wf_windows` no request)

### 3. Leverage Dinamico (Fase 3)
**Genoma**: +2 params (max_leverage, leverage_confidence_floor)

Formula:
```
p_excess = max(0, p_win - confidence_floor)
effective_leverage = 1 + (max_leverage - 1) * (p_excess / (1 - confidence_floor))
position_size_leveraged = position_size * effective_leverage
```

### 4. Portfolio Multi-Moeda (Fase 4)
**4 estagios** (atualizado):
0. Download de dados em background (Stage 0)
1. Evolucao por moeda (sequencial, reutiliza engine.py)
2. Analise de correlacao entre equity curves OOS
3. Otimizacao de pesos: Equal, Inverse Variance, Risk Parity, Min Variance (Markowitz)

**API endpoints:**
- `POST /api/evolution/portfolio/start` -- retorna imediatamente, download em background
- `GET /api/evolution/portfolio/{task_id}/status` -- progresso por moeda (downloading/running/done)
- `GET /api/evolution/portfolio/{task_id}/results` -- pesos, correlacao, genomas
- `POST /api/evolution/portfolio/{task_id}/cancel` -- cancela

### 5. Frontend Atualizado (Fase 5)
- **Toggle Single/Portfolio** no topo da pagina Evolution
- **Multi-select de moedas** com chips clicaveis
- **Walk-forward config** na UI (janelas + agregacao)
- **Metodo de portfolio** dropdown
- **Resultados portfolio**: metricas, pesos com barras visuais, matriz de correlacao colorida
- **Status por moeda** durante evolucao (downloading/running/done)
- **Store**: portfolioTaskId/portfolioStatus persistem via Zustand + localStorage

---

## Fitness composto (v2 -- rebalanceado)

```
fitness = 0.35 * sharpe_norm
        + 0.15 * calibration_bonus
        + 0.15 * profit_factor_norm
        - 0.15 * max_drawdown/100
        - 0.20 * trade_penalty^2
```

Se n_trades < 10: fitness = min(fitness, -1.0)

Suporta LONG + SHORT. Leverage afeta position_size.

**Risk modifiers (novos):**
- Realized skewness < -1.0 -> position_size * 0.75
- Amihud illiquidity > 0.7 -> +0.1% slippage por trade

---

## Evolution Engine -- Performance

### Estimativa de tempo

| Config | Candles | Individuos reais | Por genoma | Total |
|--------|---------|-----------------|-----------|-------|
| 20 pop / 50 ger / 365d 1h | 8,760 | ~32 | ~5s | **~4.5h** |
| 50 pop / 50 ger / 720d 1h | 17,280 | ~64 | ~10s | **~9h** |
| **50 pop / 100 ger / 720d 1h** | **17,280** | **~64** | **~10s** | **~18h** |

**Nota**: Walk-forward com N janelas multiplica tempo por ~N.
Portfolio com K moedas multiplica tempo por K.
Genoma agora tem 32 params (era 29).

### Otimizacoes implementadas
- **popsize fix**: `max(1, round(pop/n_params))` -- corrigido
- **Kalman pre-computado**: 1 vez por genoma (O(n))
- **Cache de features**: a cada 10 barras (10x speedup)
- **Lookback fixo**: sem `.copy()` crescente
- **Cache de resultados**: callback nao re-avalia genoma
- **Fitness sharing**: arquivo limitado a 50 membros
- **GK vol pre-computado**: 1 vez por genoma

---

## Funcionalidades -- Estado

| Feature | Status |
|---------|--------|
| Robos (paper trading) | FUNCIONAL |
| Backtest com P(win) | FUNCIONAL |
| Evolution Engine (single) | FUNCIONAL -- otimizado |
| Trades SHORT | FUNCIONAL |
| Fitness sharing (diversidade) | FUNCIONAL |
| Rolling walk-forward | FUNCIONAL |
| Leverage dinamico | FUNCIONAL |
| Portfolio multi-moeda | FUNCIONAL |
| Frontend portfolio mode | FUNCIONAL |
| TradeScorer (P(win)) | FUNCIONAL -- 14 features |
| Calibracao Brier Score | FUNCIONAL |
| WebSocket (tempo real) | FUNCIONAL |
| Evolution persiste ao trocar aba | FUNCIONAL (Zustand + localStorage) |
| Deploy genoma como robo | FUNCIONAL |
| **Portfolio download em background** | **IMPLEMENTADO 2026-02-20** |
| **Persistencia portfolio no banco** | **IMPLEMENTADO 2026-02-20** |
| **Hull Moving Average (HMA)** | **IMPLEMENTADO 2026-02-20** |
| **Garman-Klass Volatility** | **IMPLEMENTADO 2026-02-20** |
| **Return Autocorrelation** | **IMPLEMENTADO 2026-02-20** |
| **Realized Skewness** | **IMPLEMENTADO 2026-02-20** |
| **Amihud Illiquidity** | **IMPLEMENTADO 2026-02-20** |
| Backtest tab completo | PARCIAL -- falta interface completa |

---

## Proximos Passos

1. **Testar evolucao** -- rodar single-symbol e verificar diversidade + trade count
2. **Testar portfolio** -- rodar com 3+ moedas e validar download em background
3. **Bybit set_leverage()** -- implementar chamada real na API Bybit para deploy
4. **Backtest Tab completo** -- interface para testar estrategias salvas
5. **Dashboard melhorado** -- metricas de performance de robos ativos
6. **Paralelizacao** -- `workers > 1` no scipy DE

---

## Arquivos Criticos

```
backend/evolution/genome.py             -- 32 parametros evoluiveis
backend/evolution/fitness.py            -- avaliacao LONG+SHORT + leverage + risk modifiers
backend/evolution/engine.py             -- DE + fitness sharing + walk-forward
backend/evolution/walk_forward.py       -- janelas rolling walk-forward
backend/evolution/portfolio_engine.py   -- evolucao multi-moeda 4 estagios (download+evo+corr+opt)
backend/evolution/portfolio_optimizer.py-- correlacao + Markowitz/risk parity
backend/core/physics/features.py       -- 14 features fisicas
backend/core/probability/scorer.py     -- TradeScorer P(win) com 11 pesos
backend/core/strategies/base.py        -- BaseStrategy + HMA + Kalman + Hurst
backend/core/strategies/regime_filter.py -- Regime detection + HMA crossover
backend/core/robot_runner.py           -- loop dos robos
backend/database/models.py             -- PortfolioResultModel + StrategyGenomeModel
backend/api/routes/evolution.py        -- endpoints /evolution/* + /portfolio/*
frontend/src/pages/Evolution.js        -- UI single + portfolio mode
frontend/src/store/useStore.js         -- estado global Zustand
frontend/src/services/api.js           -- cliente HTTP/WS + portfolioAPI
```
