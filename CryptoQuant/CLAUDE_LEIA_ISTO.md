# Instruções para Claude – CryptoQuant

Leia primeiro (obrigatório):
- **CryptoQuant/HANDOFF_DEV.md** — estado atual, problemas, melhorias
- **CryptoQuant/STATUS.md** — status e próximos passos

Contexto do projeto:
- Projeto: CryptoQuant (evolução genética de estratégias de trading, FastAPI + React, cache SQLite, Bybit).
- Raiz do repo: pasta que contém a pasta CryptoQuant (imports são `from CryptoQuant.xxx`).
- Backend: CryptoQuant/backend/api (uvicorn app:app). Frontend: CryptoQuant/frontend (React).
- Código não usado está em CryptoQuant/deletados/ (não importar daqui no fluxo principal).

---

## Missão

**Em andamento (Claude):** Cache de 1 minuto e unificação de fonte de dados — backtest e validation passando a usar o mesmo cache que a evolução (SQLite), com base 1m para análises mais detalhadas.

Executar, **na ordem abaixo**, os próximos passos restantes:

1. **Celery no status:** corrigir ou remover dependência de Celery em `get_evolution_status` — adicionar import condicional de `celery_app` quando `USE_CELERY=True` ou remover o bloco que usa `celery_app.AsyncResult`. Arquivo: `backend/api/routes/evolution.py` (por volta da linha 789).

2. **Padronizar raiz do projeto:** usar a mesma convenção de `sys.path` em todas as rotas; analytics usa `parents[3]`, as demais `parents[4]`. Criar um helper (ex.: `backend/api/paths.py`) ou padronizar todos para `parents[4]`. Arquivo a alinhar: `backend/api/routes/analytics.py`.

3. **Testes de integração:** adicionar pelo menos um teste para evolution (start → status → completed/failed) e um para download-1m-build (com dias pequenos). Ex.: pytest em `CryptoQuant/tests/` ou `backend/tests/`.

4. **Timeout no frontend:** ajustar timeout e/ou fluxo para long-running requests (download 1m, evolution start) em `frontend/src/services/api.js`. Ex.: timeout maior para `/cache/download`, `/cache/download-1m-build`, `/evolution/start`.

5. **Log de rejeições:** garantir um único diretório canônico para logs (ex.: `CryptoQuant/logs/rejections/`) em todo o código; backend e rejection_analyzer devem usar o mesmo path.

Ao concluir cada item, atualizar HANDOFF_DEV.md e STATUS.md se o comportamento ou as prioridades mudarem.

Regras: altere só o necessário; não recrie arquivos que já existem.
