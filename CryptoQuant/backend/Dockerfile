# Backend API - rodar com docker-compose ou standalone
FROM python:3.11-slim

WORKDIR /app

# Instala dependências do sistema (se necessário)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copia projeto (raiz = /app; contém backend/, data_engine/, etc.)
COPY . /app/

# Instala CryptoQuant (pip -e . na raiz) e deps do backend
RUN pip install --no-cache-dir -e /app \
    && pip install --no-cache-dir -r /app/backend/requirements.txt

ENV PYTHONPATH=/app

EXPOSE 8000

WORKDIR /app/backend
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000"]
