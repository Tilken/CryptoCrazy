# Investigação Freeze Backend Econofisica — 2026-05-27

**Backend PID 2748** congelou estado dos 4 paper robots às ~22:06 UTC de 2026-05-26. HTTP respondia OK; tick loop parou de atualizar capital/abrir trades por ~9h15min até restart às 07:36 hoje.

## Sintomas confirmados

| Indicador | Valor |
|---|---|
| Backend PID | 2748 (alive 44h, started 25/05 11:20) |
| Health endpoint | HTTP 200, 0.2s |
| `GET /api/robots` capital | **idêntico** em 23:15 UTC e 07:18 UTC (zero mudança 8h+) |
| `backend_v2_run.log` mtime | 22:06:50 ontem (último crescimento) |
| `app.log` mtime | **25/05 13:09** (parado há 42h!) — nunca recebeu logs dos bots |
| `app.log` size | 42 MB de 50 MB max (próximo limite, mas não atingido) |
| `error.log` mtime | 25/05 13:09 (idem) |
| `econofisica.db` tabelas `robots`/`trades`/`robot_logs` | **VAZIAS** — bots só em memória |
| `evolution.log` mtime | 25/05 13:09 |
| Última linha aplicação em backend_v2_run.log (126581) | `[Robot e32c3f0a...] Chop filter: blocked BUY (hurst=0.950>=0.85, range=0.0025<0.005)` |
| Pós linha 126581 até 126590+ | Apenas `GET tickers BNBUSDT` (~12k hits em 9h) e GET telegram getUpdates |

## Hipóteses (ordem de probabilidade)

### 1. Logging handler corrompido + tick loop continuou no escuro (alta probabilidade)

- `setup_logging()` em `backend/core/logging_config.py` configura `RotatingFileHandler(app.log, maxBytes=50MB)`. Quando o backend foi iniciado via `start_backend.bat` em 25/05 13:09, o handler abriu app.log.
- A partir desse momento, app.log/error.log/evolution.log **nunca mais cresceram** — todos parados na mesma timestamp 25/05 13:09. Isso sugere que o **logging_config.setup_logging() rodou uma vez na import-time e os handlers foram fechados ou substituídos** em algum lugar (talvez uvicorn substitui root handlers no reload, ou processo filho herdou o file descriptor sem flush).
- O `backend_v2_run.log` (stdout/stderr redirect do `start_backend.bat`) continuou funcionando até 22:06 ontem porque é capturado pelo CMD redirect — não passa pelo `RotatingFileHandler`.
- **Por que parou em 22:06?** O stdout buffer do CMD pode ter atingido limite OU o processo ficou em estado onde nada novo é impresso (mas HTTP server thread separada segue OK).

### 2. Tick task asyncio cancelled silenciosamente

- Em `robot_runner.py:494-501` o tick loop tem `try/except` que captura tudo e re-levanta `CancelledError`. Se uma task foi cancelled por algum outro caminho (e.g. exception em `bybit.close()` em finally), o loop encerra sem log.
- Mas **nenhum log mostra cancel ou exception** antes do freeze — só "Chop filter blocked" normal.

### 3. asyncio event loop drift no Windows (baixa)

- `interval_secs` vem de `POLL_INTERVAL[timeframe]` (5m → tipicamente 300s). Se o asyncio loop entra em deadlock leve, o tick acontece mas leva mais tempo. Não explica 9h sem update.

### 4. Bybit silenciosamente bloqueou requests específicos (baixa)

- Log mostra **continuous HTTP 200** nos GET BNBUSDT — Bybit respondendo. Mas BNB nunca operou nem antes nem depois → talvez o robot BNB está em algum loop interno polling sem nunca processar.

### Causa raiz mais provável

**Combinação de (1) + (2)**: o handler app.log nunca recebeu logs dos bots (substituído após start), o backend_v2_run.log foi onde tudo caía via stdout. Em 22:06, alguma exception em uma task individual de robot levou ao log final "Chop filter" e depois algo travou (talvez `_reconcile_position`, `watchdog_task`, ou um await `bybit.get_*` que ficou pendente sem timeout).

**Sem stacktrace** no log = exception suprimida pelo `try/except Exception` genérico em `chop_filter` (linha 772) ou em outro lugar do tick.

## Por que kill-switch não armou

DD agregado -5.59% está acima Tier 1 (5%) mas abaixo Tier 2 (10%). Felipe configurou kill em -15%. Robôs individualmente:
- BTC_top2 já em -10.42% (perigoso, tocando Tier 2 individual)
- Demais entre -0.15% e -6.93%

Mas mais importante: **kill-switch precisa do tick loop pra avaliar** — se tick não roda, kill não dispara. Defesa em profundidade falha.

## Recomendações sem fix imediato

1. **Watchdog externo**: processo separado que polla `GET /api/robots` a cada 60s e mata+restart backend se `updated_at` ficar stale >5min.
2. **Persistência de robots em DB**: estado in-memory + DB write-through a cada tick. Hoje DB está vazia — restart perde tudo.
3. **Forçar handlers stderr**: `logging.handlers.QueueHandler` + `QueueListener` evita lock contention. RotatingFileHandler no Windows tem race conditions com multi-thread.
4. **Timeout explícito em todos `bybit.get_*` calls**: hoje usam default httpx timeout (~5s) mas chained awaits podem somar minutos.
5. **Tornar tick errors loud**: o `except Exception: pass` na chop_filter (linha 772) é o suspeito principal — silencia tudo.

Nenhuma dessas vai ser aplicada neste restart, conforme instrução do Felipe.
