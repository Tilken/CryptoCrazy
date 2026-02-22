# External Integrations

**Analysis Date:** 2026-02-22

## APIs & External Services

**Cryptocurrency Exchange:**
- Bybit - Perpetual futures trading and market data
  - SDK/Client: `pybit>=5.6.2` (Unified Trading HTTP API)
  - Configuration: `BYBIT_TESTNET` env var (boolean, routes to testnet/mainnet)
  - Implementation: `backend/core/execution/bybit_client.py`
  - Endpoints consumed:
    - `/v5/market/kline` - Historical OHLCV candlestick data
    - `/v5/market/tickers` - Current ticker prices
    - `/v5/market/orderbook` - L2 order book snapshots
    - `/v5/market/recent-trade` - Public trade history
    - `/v5/market/open-interest` - Open interest data
    - `/v5/position` - User positions (requires auth)
    - `/v5/order/create` - Place orders (requires auth)
    - `/v5/order/leverage-set` - Set leverage (requires auth)

**Messaging/Alerts:**
- Telegram - Alert notifications (optional, if configured)
  - API endpoint: `https://api.telegram.org/bot{token}/sendMessage`
  - Required credentials: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
  - Implementation: `backend/core/alerts.py` (async httpx client)
  - Alert types:
    - Drawdown alerts (critical)
    - Evolution completion notifications
    - Error alerts

## Data Storage

**Databases:**
- SQLite (primary, dev/test environment)
  - Type: File-based relational database
  - Connection: `sqlite+aiosqlite:///econofisica.db` (configurable via DATABASE_URL)
  - Client: SQLAlchemy 2.0.30+ ORM
  - Async driver: aiosqlite 0.20.0
  - Configuration: `backend/database/db.py`
  - Models: `backend/database/models.py`
  - Initialization: `init_db()` in lifespan of `backend/api/app.py`

**File Storage:**
- Local filesystem only
  - Logs: `logs/` directory with rotating handlers
    - `app.log` - All application logs (50MB rotating, 5 backups)
    - `error.log` - Warnings and errors only (20MB rotating, 3 backups)
    - `evolution.log` - Evolution engine logs (50MB rotating, 5 backups)
  - Database file: `econofisica.db` (SQLite, in project root)
  - No cloud storage integration detected

**Caching:**
- None detected in production code
- Memory-only state management in frontend (Zustand store)
- No Redis, Memcached, or distributed cache

## Authentication & Identity

**Auth Provider:**
- Custom JWT-based authentication (no OAuth2/external provider)
  - Implementation: `backend/api/auth.py`
  - Algorithm: HS256 (HMAC SHA-256)
  - Token expiration: 1440 minutes (24 hours, configurable)
  - Secret key: `SECRET_KEY` env var (minimum 32 characters)
  - HTTP Bearer token in Authorization header
  - Endpoints:
    - `POST /api/auth/token` - Generate JWT (requires secret)
    - `GET /api/auth/verify` - Verify token validity
  - Dev mode: Skips auth if SECRET_KEY is default value

**Bybit API Authentication:**
- API Key/Secret pair (for authenticated endpoints)
  - Credentials: `api_key` and `api_secret` (not stored in env, expected at runtime)
  - Implementation: Passed to `BybitClient` in `backend/core/execution/bybit_client.py`
  - Uses pybit HTTP session for authenticated requests

## Monitoring & Observability

**Error Tracking:**
- None detected - errors logged to files only

**Logs:**
- Structured logging with structlog 24.1.0
  - Format: JSON for production
  - Configuration: `backend/core/logging_config.py`
  - Processors: Timestamp, log level, exception info, context variables
  - Correlation ID: Added via middleware (X-Correlation-ID header)
  - Logging levels configurable via `LOG_LEVEL` env var (default: INFO)
  - File rotation: 50MB per file with backup retention
  - Multiple log streams: app.log, error.log, evolution.log

**Metrics & Observability:**
- Prometheus metrics exposed at `/metrics` endpoint
  - Client: prometheus-client 0.20.0
  - Implementation: `backend/api/metrics.py`
  - Metrics collected:
    - `econofisica_evolutions_total` - Counter of evolution runs started
    - `econofisica_evolution_duration_seconds` - Histogram of evolution duration
    - `econofisica_active_robots` - Gauge of currently running robots
    - `econofisica_total_equity_usd` - Gauge of aggregated equity
    - `econofisica_trades_total` - Counter of trades by direction and result
    - `econofisica_api_requests_total` - Counter of HTTP requests by method/endpoint/status
    - `econofisica_api_request_duration_seconds` - Histogram of request latency
  - Middleware: `metrics_middleware` attaches to all HTTP requests

## CI/CD & Deployment

**Hosting:**
- Self-hosted or containerized deployment assumed
- Not configured for specific cloud platform
- GitHub repository used for source control

**CI Pipeline:**
- GitHub Actions workflow: `.github/workflows/test.yml`
  - Trigger: On push/PR to paths containing 'Econofisica/**'
  - Runtime: Python 3.11 on ubuntu-latest
  - Steps:
    1. Checkout code
    2. Setup Python 3.11 with pip caching
    3. Install dependencies (requirements.txt + requirements-dev.txt)
    4. Lint with ruff (backend/ only)
    5. Run pytest with coverage reporting
    6. Upload coverage artifact (htmlcov/)
  - No deployment step configured

## Environment Configuration

**Required env vars:**
- `DATABASE_URL` - SQLite connection string
- `API_PORT` - Backend listening port (default 8001)
- `CORS_ORIGINS` - Frontend URLs for CORS
- `BYBIT_TESTNET` - boolean flag
- `SECRET_KEY` - JWT signing key (min 32 chars, **critical for production**)
- `JWT_ALGORITHM` - JWT algorithm (default HS256)
- `JWT_EXPIRE_MINUTES` - Token TTL (default 1440)

**Optional env vars:**
- `ENCRYPTION_KEY` - Fernet key for encrypting stored API keys
- `TELEGRAM_BOT_TOKEN` - Telegram bot token for alerts
- `TELEGRAM_CHAT_ID` - Telegram chat ID for alerts
- `LOG_LEVEL` - Logging verbosity (default INFO)
- `LOG_DIR` - Directory for log files (default logs)

**Secrets location:**
- `.env` file (git-ignored, never committed)
- Template provided: `.env.example`
- In production, inject via environment variables or secret management system

## Webhooks & Callbacks

**Incoming:**
- WebSocket endpoints (client initiated):
  - `ws://localhost:8001/ws` - Global robot events broadcast
  - `ws://localhost:8001/ws/{robot_id}` - Robot-specific events
  - Implementation: `backend/api/routes/ws.py`, `backend/api/websocket/manager.py`
  - Supports ping/pong keep-alive

**Outgoing:**
- Telegram alerts (via Telegram Bot API sendMessage)
- No outgoing webhooks to other services detected
- No Bybit webhooks configured (polling-based only)

## Data Flow & Integrations Summary

```
┌─────────────────────────────────────────────────────────────┐
│                    Frontend (React)                          │
│  - Vite dev server (port 5173)                              │
│  - Zustand state management                                 │
│  - Recharts + lightweight-charts for visualization          │
└──────────────┬──────────────────────────────────────────────┘
               │ HTTP/WebSocket
               ↓
┌─────────────────────────────────────────────────────────────┐
│            FastAPI Backend (port 8001)                      │
│  - REST endpoints: /api/robots, /api/evolution, etc.       │
│  - WebSocket: /ws, /ws/{robot_id}                          │
│  - Metrics: /metrics (Prometheus)                          │
│  - Auth: JWT-based, /api/auth/token                        │
└──────────────┬──────────────────────────────────────────────┘
               │
    ┌──────────┼──────────┬──────────────┐
    ↓          ↓          ↓              ↓
 SQLite    Bybit API  Telegram     Logs/Metrics
econofisica  (trades)  (alerts)    (file-based)
   .db      (market)
          (microstructure)
```

---

*Integration audit: 2026-02-22*
