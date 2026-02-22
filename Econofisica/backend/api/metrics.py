"""
Métricas Prometheus para monitoramento.

Expõe:
  GET /metrics — métricas em formato Prometheus

Métricas:
  - evolutions_total: Total de evoluções iniciadas
  - evolution_duration_seconds: Duração das evoluções
  - active_robots: Robôs ativos no momento
  - total_equity_usd: Equity total dos robôs
  - trades_total: Total de trades executados
  - api_requests_total: Requests HTTP por endpoint
  - api_request_duration_seconds: Latência de requests
"""
import time
import logging

from fastapi import APIRouter, Request, Response
from prometheus_client import (
    Counter,
    Histogram,
    Gauge,
    generate_latest,
    CONTENT_TYPE_LATEST,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["metrics"])

# ---------------------------------------------------------------------------
# Métricas
# ---------------------------------------------------------------------------

evolutions_total = Counter(
    "econofisica_evolutions_total",
    "Total evolution runs started",
    ["symbol", "timeframe"],
)

evolution_duration_seconds = Histogram(
    "econofisica_evolution_duration_seconds",
    "Evolution run duration",
    buckets=[60, 300, 600, 1800, 3600, 7200, 14400, 28800],
)

active_robots = Gauge(
    "econofisica_active_robots",
    "Currently running robots",
)

total_equity_usd = Gauge(
    "econofisica_total_equity_usd",
    "Aggregated equity across all robots",
)

trades_total = Counter(
    "econofisica_trades_total",
    "Total trades executed",
    ["direction", "result"],  # direction=long/short, result=win/loss
)

api_requests_total = Counter(
    "econofisica_api_requests_total",
    "Total API requests",
    ["method", "endpoint", "status"],
)

api_request_duration_seconds = Histogram(
    "econofisica_api_request_duration_seconds",
    "API request duration",
    ["method", "endpoint"],
)


# ---------------------------------------------------------------------------
# Middleware para métricas de request
# ---------------------------------------------------------------------------

async def metrics_middleware(request: Request, call_next):
    """Middleware que registra métricas de cada request."""
    start = time.time()
    response = await call_next(request)
    duration = time.time() - start

    # Simplifica path (remove IDs variáveis)
    path = request.url.path
    # Ex: /api/robots/abc-123/trades -> /api/robots/{id}/trades
    parts = path.split("/")
    simplified = "/".join(
        "{id}" if (len(p) > 8 and "-" in p) else p
        for p in parts
    )

    api_requests_total.labels(
        method=request.method,
        endpoint=simplified,
        status=str(response.status_code),
    ).inc()

    api_request_duration_seconds.labels(
        method=request.method,
        endpoint=simplified,
    ).observe(duration)

    return response


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.get("/metrics")
async def prometheus_metrics():
    """Endpoint Prometheus para scraping de métricas."""
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )
