# Prompt para continuar no Claude

Copie e cole o bloco abaixo no Claude. Use só quando for retomar o trabalho no CryptoQuant.

---

```
Projeto: CryptoQuant (evolução genética de estratégias de trading, FastAPI + React, cache SQLite, Bybit).

Contexto obrigatório (leia primeiro):
- CryptoQuant/HANDOFF_DEV.md — estado atual, problemas, melhorias
- CryptoQuant/STATUS.md — status e próximos passos

Raiz do repo: pasta que contém a pasta CryptoQuant (imports são `from CryptoQuant.xxx`).
Backend: CryptoQuant/backend/api (uvicorn app:app). Frontend: CryptoQuant/frontend (React).

Código não usado está em CryptoQuant/deletados/ (não importar daqui no fluxo principal).

Missão: [DESCREVA AQUI A TAREFA, ex: "Unificar backtest e validation para usarem o cache SQLite em vez de get_data_cache()" ou "Corrigir import de celery_app no get_evolution_status quando USE_CELERY=True".]

Regras: altere só o necessário; não recrie arquivos que já existem; mantenha HANDOFF_DEV.md e STATUS.md atualizados se mudar comportamento ou prioridades.
```

---

**Como usar:** substitua `[DESCREVA AQUI A TAREFA]` pela tarefa concreta do momento. Assim o Claude lê os dois docs e age sem repetir contexto longo. Para uma sessão única com todos os próximos passos, use o "Prompt completo" abaixo.

---

## Prompt completo (próximos passos)

Copie o bloco abaixo e cole no Claude; ele deve ler HANDOFF_DEV.md e STATUS.md e executar os itens na ordem.

```
Projeto: CryptoQuant (evolução genética de estratégias de trading, FastAPI + React, cache SQLite, Bybit).

Contexto obrigatório (leia primeiro):
- CryptoQuant/HANDOFF_DEV.md — estado atual, problemas, melhorias
- CryptoQuant/STATUS.md — status e próximos passos

Raiz do repo: pasta que contém a pasta CryptoQuant (imports são `from CryptoQuant.xxx`).
Backend: CryptoQuant/backend/api (uvicorn app:app). Frontend: CryptoQuant/frontend (React).

Código não usado está em CryptoQuant/deletados/ (não importar daqui no fluxo principal).

Missão: Executar, na ordem abaixo, os próximos passos do projeto CryptoQuant (conforme STATUS.md):

1. Unificar fonte de dados: backtest e validation devem usar o mesmo cache que a evolução (SQLite via download_and_cache_historical_data), em vez de get_data_cache().load() — arquivos: backend/api/routes/backtest.py, backend/api/routes/validation.py.
2. Celery no status: corrigir ou remover dependência de Celery em get_evolution_status — adicionar import condicional de celery_app quando USE_CELERY=True ou remover o bloco que usa celery_app.AsyncResult; arquivo: backend/api/routes/evolution.py (por volta da linha 789).
3. Padronizar raiz do projeto: usar a mesma convenção de sys.path em todas as rotas; analytics usa parents[3], as demais parents[4] — criar um helper (ex.: backend/api/paths.py) ou padronizar todos para parents[4]; arquivo a alinhar: backend/api/routes/analytics.py.
4. Testes de integração: adicionar pelo menos um teste para evolution (start → status → completed/failed) e um para download-1m-build (com dias pequenos), ex.: pytest em CryptoQuant/tests/ ou backend/tests/.
5. Timeout no frontend: ajustar timeout e/ou fluxo para long-running requests (download 1m, evolution start) em frontend/src/services/api.js (ex.: timeout maior para /cache/download, /cache/download-1m-build, /evolution/start).

Ao concluir cada item, atualizar HANDOFF_DEV.md e STATUS.md se o comportamento ou as prioridades mudarem.

Regras: altere só o necessário; não recrie arquivos que já existem; mantenha HANDOFF_DEV.md e STATUS.md atualizados se mudar comportamento ou prioridades.
```
