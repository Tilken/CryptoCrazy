# Technology Stack

**Analysis Date:** 2026-02-22

## Languages

**Primary:**
- Python 3.11 - Backend API and core trading logic
- JavaScript (ES6+) - Frontend UI and client

**Secondary:**
- TypeScript - Not detected, plain JavaScript/JSX
- SQL - SQLite database queries via SQLAlchemy ORM

## Runtime

**Environment:**
- Python 3.11 (specified in GitHub Actions workflow `.github/workflows/test.yml`)
- Node.js LTS (inferred from frontend package.json)

**Package Manager:**
- Backend: pip with requirements.txt
  - Lockfile: Not detected (using pinned versions in requirements.txt)
- Frontend: npm
  - Lockfile: package-lock.json (present)

## Frameworks

**Core:**
- FastAPI 0.111.0+ - REST API framework and WebSocket support (`backend/api/app.py`)
- Uvicorn 0.30.1+ with standard extras - ASGI server for FastAPI

**Frontend:**
- React 18.3.1+ - UI library
- React Router DOM 6.24.0+ - Client-side routing (`frontend/src/pages/`)
- Vite 5.3.4 - Build tool and dev server (`frontend/vite.config.js`)

**Data Processing:**
- SQLAlchemy 2.0.30+ - ORM for database models (`backend/database/db.py`, `backend/database/models.py`)
- Pandas 2.2.2+ - DataFrame operations for OHLCV analysis (`backend/core/physics/features.py`)
- NumPy 1.26.4+ - Numerical computations
- SciPy 1.13.1+ - Scientific computing (Hurst, Kalman, entropy calculations)

**Testing:**
- Pytest 8.0.0 - Test runner (`backend/tests/`, `pytest.ini`)
- Pytest-asyncio 0.23.5 - Async test support
- Pytest-cov 4.1.0 - Coverage reporting

**Build/Dev:**
- Ruff 0.3.0 - Python linter and formatter
- @vitejs/plugin-react 4.3.1 - JSX support for Vite

## Key Dependencies

**Critical:**
- pybit 5.6.2 - Bybit unified trading API client (`backend/core/execution/bybit_client.py`)
- aiosqlite 0.20.0 - Async SQLite driver for non-blocking database I/O
- httpx 0.27.0 - Async HTTP client for API calls and Telegram alerts (`backend/core/alerts.py`)

**Security:**
- cryptography 42.0.5 - Fernet encryption for API keys (`backend/config/settings.py`)
- PyJWT 2.8.0 - JWT token creation and validation (`backend/api/auth.py`)

**Configuration:**
- python-dotenv 1.0.1 - Environment variable loading from .env
- pydantic 2.7.1 - Data validation
- pydantic-settings 2.2.1 - Settings management from environment (`backend/config/settings.py`)

**Infrastructure:**
- structlog 24.1.0 - Structured logging with JSON output (`backend/core/logging_config.py`)
- prometheus-client 0.20.0 - Prometheus metrics collection (`backend/api/metrics.py`)
- python-multipart 0.0.9 - Form data parsing for FastAPI

**Frontend UI:**
- recharts 2.12.7 - React charting library for dashboard visualization
- lightweight-charts 4.2.0 - Lightweight charting library for trading charts
- zustand 4.5.4 - State management library (`frontend/src/store/useStore.js`)
- axios 1.7.2 - HTTP client for API communication
- date-fns 3.6.0 - Date formatting and manipulation

## Configuration

**Environment:**
- `.env` file (git-ignored) - Contains secrets and configuration
- `.env.example` - Template with required configuration keys
- Settings loaded via Pydantic: `backend/config/settings.py`
- Configuration includes: database URL, API port, CORS origins, Bybit credentials, JWT settings, Telegram alerts, logging level

**Key Environment Variables:**
- `DATABASE_URL` - SQLite connection string (default: `sqlite+aiosqlite:///econofisica.db`)
- `API_PORT` - Backend API port (default: 8001)
- `CORS_ORIGINS` - Comma-separated frontend URLs
- `BYBIT_TESTNET` - Boolean flag for testnet/mainnet (default: true)
- `SECRET_KEY` - JWT signing key (min 32 chars, required in production)
- `ENCRYPTION_KEY` - Fernet key for API key encryption (optional)
- `JWT_ALGORITHM` - Algorithm for JWT (default: HS256)
- `JWT_EXPIRE_MINUTES` - Token expiration (default: 1440 = 24 hours)
- `TELEGRAM_BOT_TOKEN` - Optional for alerts
- `TELEGRAM_CHAT_ID` - Optional for alerts
- `LOG_LEVEL` - Logging verbosity (default: INFO)
- `LOG_DIR` - Log file directory (default: logs)

**Build:**
- Vite configuration: `frontend/vite.config.js` (port 5173, proxy to backend 8001)
- Pytest configuration: `pytest.ini` (asyncio_mode=auto, testpaths=backend/tests)
- GitHub Actions CI: `.github/workflows/test.yml` (Python 3.11, ruff lint, pytest coverage)

## Platform Requirements

**Development:**
- Python 3.11+
- Node.js 18+ (for frontend build and dev server)
- npm or yarn (package manager)
- Git (for version control)
- SQLite (included with Python)
- UNIX-like shell (for start_backend.bat equivalent - currently Windows batch scripts)

**Production:**
- Python 3.11+ runtime
- Node.js runtime (frontend build artifacts)
- Hosting: Self-hosted or containerized deployment
- SQLite database (or migration to PostgreSQL recommended for scaling)
- Bybit API credentials (testnet or mainnet)

---

*Stack analysis: 2026-02-22*
