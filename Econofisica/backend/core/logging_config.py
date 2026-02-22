"""
Logging estruturado com structlog.

Configurações:
  - JSON format para produção
  - Rotação de arquivos (50MB, 5 backups)
  - Separação: app.log, error.log, evolution.log
  - Correlation ID por request (middleware FastAPI)

Uso:
  from backend.core.logging_config import get_logger
  log = get_logger(__name__)
  log.info("evolution_started", task_id="abc", symbol="BTCUSDT")
"""
import os
import logging
from logging.handlers import RotatingFileHandler

import structlog

from backend.config.settings import settings


def setup_logging():
    """Configura logging estruturado com structlog + rotação de arquivos."""
    log_dir = settings.log_dir
    os.makedirs(log_dir, exist_ok=True)

    log_level = getattr(logging, settings.log_level, logging.INFO)

    # --- Handlers ---

    # App log (tudo)
    app_handler = RotatingFileHandler(
        os.path.join(log_dir, "app.log"),
        maxBytes=50_000_000,  # 50MB
        backupCount=5,
        encoding="utf-8",
    )
    app_handler.setLevel(log_level)

    # Error log (WARNING+)
    error_handler = RotatingFileHandler(
        os.path.join(log_dir, "error.log"),
        maxBytes=20_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    error_handler.setLevel(logging.WARNING)

    # Evolution log (filtrado)
    evolution_handler = RotatingFileHandler(
        os.path.join(log_dir, "evolution.log"),
        maxBytes=50_000_000,
        backupCount=5,
        encoding="utf-8",
    )
    evolution_handler.setLevel(log_level)
    evolution_handler.addFilter(logging.Filter("backend.evolution"))

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(log_level)

    # --- Configure stdlib logging ---
    root = logging.getLogger()
    root.setLevel(log_level)
    root.handlers.clear()
    root.addHandler(app_handler)
    root.addHandler(error_handler)
    root.addHandler(console_handler)

    # Evolution logger gets its own file
    evo_logger = logging.getLogger("backend.evolution")
    evo_logger.addHandler(evolution_handler)

    # --- Configure structlog ---
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.JSONRenderer(),
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = None):
    """Retorna um structlog logger."""
    return structlog.get_logger(name)


# Auto-setup ao importar
setup_logging()
