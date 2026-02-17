# Handoff para Desenvolvedor – CryptoQuant

Documento de passagem de contexto: estado atual do projeto, problemas conhecidos e melhorias recomendadas. Baseado em revisão linha a linha do código ativo (excluindo `deletados/`).

---

## 1. Visão geral

- **Stack:** Backend FastAPI (Python 3.11), frontend React (Zustand, React Query), SQLite para cache de dados e estratégias, Bybit como fonte de dados.
- **Objetivo:** Sistema de evolução genética de estratégias de trading (GP/DEAP), com filtros, validação (CPCV, DSR, Walk-Forward), backtest vetorizado (VectorBT + fast_backtester) e cache de OHLCV.
- **Raiz de execução:** O projeto deve ser executado com a pasta **pai de `CryptoQuant`** no `PYTHONPATH` (ex.: `CryptoCrazy`), para que `from CryptoQuant.xxx` funcione. Backend roda em `backend/api/` (uvicorn app:app).

---

## 2. Onde estamos – o que está funcionando

- **API REST:** Health, Data, Cache (list/cached, stats, download, download-1m-build, delete), Evolution (start, status, cancel, jobs), Backtest (run, strategies), Portfolio (optimize), Validation (walk-forward), Analytics (analyzer). Live trading (live/) carregado sob demanda.
- **Evolução genética:** Start em thread em background, callback de progresso, fitness_history limitado a 150 entradas (evita payload grande e QuotaExceeded no frontend). Filtros com try/except por filtro e extração de parâmetros via `_param()` (evita float vs dict). Rejeições registradas em `rejection_stats` e em arquivo (rejection_analyzer). Multi-timeframe com freq do backtester por intervalo (1m→1min, 1h→1h, etc.).
- **Cache de dados:** SQLite (tabela `market_data`), download por símbolo/intervalo/dias, validação de qualidade (gaps, duplicatas), fluxo “baixar 1m e construir 5m/15m/1h/4h/1d” via resample com pandas.
- **Frontend:** Data Manager com seção “Base 1m”, download por timeframe, tabela de cache **agrupada por símbolo**. Evolution Lab com config (incl. `max_allowed_data_gap_hours`), progresso, RejectionStats. Estado global (Zustand) **não** persiste `evolutionTasks` no localStorage (apenas selectedSymbol, selectedInterval, sidebarOpen, activeEvolutionIds).
- **Validação:** Validator com tratamento defensivo para `trades_per_week` (dict/array/escalar). Sharpe no fast_backtester com guard para desvio zero; drawdown com guard para peak zero.

---

## 3. Maiores problemas atuais

### 3.1 Críticos

1. **Celery não utilizado mas referenciado no status**  
   Em `backend/api/routes/evolution.py`, quando `USE_CELERY = False` (atual), tarefas não têm `celery_id`. Porém, em `get_evolution_status` (por volta da linha 789), se existir `celery_id`, o código usa `celery_app.AsyncResult(celery_id)` **sem importar `celery_app`**. Se alguém ativar Celery sem adicionar `from ...tasks.celery_tasks import celery_app` (e opcionalmente `run_evolution_task`), o endpoint de status quebrará para tarefas enfileiradas. **Ação:** Manter `USE_CELERY = False` ou adicionar import condicional de `celery_app` e `run_evolution_task` quando Celery for usado.

2. **Dois sistemas de cache de dados**  
   - **SQLite (market_data_cache):** usado por Evolution, Data Cache API, download e “download-1m-build”.  
   - **data_engine.data_cache (DataCache/get_data_cache):** usado por Backtest e Validation (walk-forward) para carregar/salvar em memória.  
   Ou seja: evolução usa o banco; backtest/validação podem usar um cache em memória diferente. Risco de inconsistência (ex.: dados no SQLite mas backtest ainda usando dataset antigo em memória). **Ação:** Unificar: backtest e validation passarem a usar `download_and_cache_historical_data` (ou leitura direta do SQLite) em vez de `get_data_cache().load()`.

3. **Path do projeto em rotas**  
   A maioria das rotas usa `Path(__file__).resolve().parents[4]` (pasta pai de `CryptoQuant`). Em `backend/api/routes/analytics.py` está `parents[3]` (aponta para dentro de `CryptoQuant`). Dependendo de como o servidor é iniciado, isso pode gerar importações diferentes. **Ação:** Padronizar: usar sempre a mesma convenção (ex.: raiz = pasta que contém `CryptoQuant`) e um único helper em um módulo compartilhado (ex.: `backend.api.paths`).

### 3.2 Importantes

4. **Log de rejeições em dois lugares**  
   `rejection_analyzer` usa `Path(__file__).resolve().parent.parent` → `CryptoQuant/logs/rejections/`. Se o backend for rodado de outro diretório, pode haver confusão com `backend/logs/` (onde por vezes aparecem arquivos de rejeição). **Ação:** Definir um único diretório canônico (ex.: `CryptoQuant/logs/rejections/`) e documentar; garantir que o backend use o mesmo path quando chamar o analyzer.

5. **Fitness alto e 0 aprovadas**  
   O “Melhor Fitness” exibido é in-sample (treino). Aprovação depende de filtros + validação OOS + multi-timeframe. Usuários podem achar estranho “fitness alto e nenhuma estratégia aprovada”. **Ação:** Já existe texto em RejectionStats; manter labels claros (“Melhor Fitness (in-sample)”) e explicar que aprovação depende de filtros e validação; opcional: penalizar no UI quando há falha em multi-timeframe.

6. **Timeout e requests longos**  
   `api.js` usa timeout 30s. Download 1m (4 anos) ou evolução longa podem exceder. **Ação:** Aumentar timeout para endpoints pesados (ex.: cache download, evolution start) ou usar streaming/background job + polling.

### 3.3 Menores

7. **CORS** fixo para `localhost:3000` e `127.0.0.1:3000`; em produção será preciso configurar origens.
8. **WebSocket** em `app.py`: apenas ecoa mensagens; o frontend usa polling para evolution status (funcional).
9. **Live trading** (`routes/live.py`): presente mas não integrado ao fluxo de evolução/backtest; depende de estratégias no DB.

---

## 4. Melhorias recomendadas (prioridade)

### Alta

- Unificar fonte de dados: backtest e validation usarem o mesmo cache (SQLite) que a evolução.
- Corrigir/condicionalizar uso de Celery no status (import de `celery_app` quando `USE_CELERY=True`) ou remover trecho Celery do `get_evolution_status` se Celery não for usado.
- Padronizar `sys.path` / raiz do projeto em todas as rotas (um único `_root` ou helper).

### Média

- Aumentar timeout da API client para download e evolution; ou documentar que evolução deve ser acompanhada por polling.
- Garantir um único diretório para logs de rejeição e usá-lo de forma consistente no backend e no analyzer.
- Testes automatizados: pelo menos um teste de integração para “evolution start → status → completed/failed” e um para “download-1m-build” (pode ser com dias pequenos).

### Baixa

- CORS configurável por ambiente.
- Documentar diferença entre DataCache (data_engine) e market_data_cache (SQLite) até que se unifiquem.

---

## 5. Detalhe por área (referência rápida)

| Área | Arquivos principais | Observação |
|------|---------------------|------------|
| **API** | `backend/api/app.py`, `routes/*.py` | evolution, data_cache, backtest, portfolio, validation, analytics, data, live |
| **Evolução** | `evolution/evolver.py`, `evolution/filters.py`, `evolution/monte_carlo.py` | FilterChain com _param(); try/except por filtro; DATA_QUALITY_CHECK |
| **Cache** | `backend/database/market_data_cache.py`, `routes/data_cache.py` | download_and_cache_historical_data, download_1m_and_build_timeframes, resample_ohlcv |
| **Backtest** | `simulation/fast_backtester.py`, `simulation/backtester.py` | fast_backtest, VectorBTBacktester; freq por intervalo em evolution |
| **Validação** | `validation/validator.py`, `cpcv.py`, `dsr.py`, `walk_forward.py` | validate_strategy; trades_per_week defensivo |
| **Indicadores** | `indicators/technical_indicators.py`, `create_features_from_indicators` | Usado por evolution e backtest quando há strategy_id/indicators |
| **Rejeições** | `analysis/rejection_analyzer.py` | Log em `CryptoQuant/logs/rejections/rejections_YYYYMMDD.jsonl` |
| **Frontend** | `frontend/src/pages/DataManager.js`, `EvolutionLab.js`, `store/useAppStore.js`, `services/api.js` | Data Manager agrupado por símbolo; evolution sem persistir tasks |
| **DB** | `backend/database/models.py`, `database.py`, `crud.py` | Strategy, MarketData, Backtest, etc. |

---

## 6. O que foi movido para `deletados/`

- **workflow/** (miner, databank, strategy_log)  
- **production/** (executor, manager, alerts, monitor)  
- **risk/** (position_sizing)  
- **seed_strategies.py**, **fitness_with_validation.py**, **post_mining_validator.py**, **stress_testing.py**  

Nenhum deles é usado pela API nem pelo frontend atuais. Ver `deletados/README.md` se precisar reativar ou rodar scripts legados.

---

## 7. Como rodar (resumo)

- **Backend:** Na raiz do repositório (pasta que contém `CryptoQuant`):  
  `cd CryptoQuant/backend/api && uvicorn app:app --host 0.0.0.0 --port 8000`
- **Frontend:** `cd CryptoQuant/frontend && npm install && npm start` (porta 3000).
- **Variável:** `REACT_APP_API_URL` para URL do backend (default `http://localhost:8000`).

---

*Documento gerado para handoff ao dev. Atualizar conforme decisões e mudanças no código.*
