# CryptoQuant Backend API

FastAPI com endpoints REST e WebSocket.

## Rodar localmente (na raiz do projeto CryptoQuant)

```bash
# Na raiz CryptoQuant/
pip install -e .
pip install -r backend/requirements.txt
cd backend
python -m uvicorn api.app:app --reload --host 0.0.0.0 --port 8000
```

Ou a partir da raiz com módulo:

```bash
cd CryptoQuant
uvicorn backend.api.app:app --reload --host 0.0.0.0 --port 8000
```

## Rodar com Docker

Na raiz do projeto:

```bash
docker-compose up -d api
```

API: http://localhost:8000  
Docs: http://localhost:8000/docs

## Endpoints

- `GET /health` - Health check
- `POST /api/v1/data/fetch` - Buscar dados Bybit
- `GET /api/v1/data/symbols` - Listar símbolos
- `POST /api/v1/evolution/start` - Iniciar evolução (background)
- `GET /api/v1/evolution/status/{job_id}` - Status do job
- `POST /api/v1/backtest/run` - Rodar backtest
- `POST /api/v1/portfolio/optimize` - Otimizar portfólio
- `WS /ws/{client_id}` - WebSocket

## Celery (opcional, para tarefas pesadas)

Quando quiser mover a evolução genética para fora do processo da API:

```bash
cd CryptoQuant/backend
pip install -r requirements.txt  # garante Celery/Redis instalados
celery -A api.tasks.celery_tasks worker --loglevel=info
```

Configure `CELERY_BROKER_URL` e `CELERY_RESULT_BACKEND` (por padrão `redis://localhost:6379/0`).
