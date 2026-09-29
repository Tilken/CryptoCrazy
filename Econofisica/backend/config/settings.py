"""
Configurações centralizadas via pydantic-settings + .env.

Uso:
  from backend.config.settings import settings
  print(settings.database_url)
"""
import logging
import os
from typing import Optional
from pydantic_settings import BaseSettings
from cryptography.fernet import Fernet

_logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    # Database
    database_url: str = "sqlite+aiosqlite:///econofisica.db"

    # API
    api_port: int = 8001
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173,http://127.0.0.1:3000"

    # Bybit
    bybit_testnet: bool = True

    # Security
    secret_key: str = "dev-secret-key-change-in-production-min-32-chars!"
    encryption_key: str = ""  # Fernet key (gerada se vazia)

    # JWT
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440  # 24 horas

    # Telegram alerts (opcional)
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None

    # Risk Management Global
    max_global_drawdown_pct: float = 20.0  # Kill-switch se DD agregado > 20%

    # v2 2026-05-25: gate de holding period mínimo (reduz turnover)
    min_hold_hours: float = 4.0
    # v2 2026-05-25 (fix #2): physics em 1h em vez de 15m → menos bars,
    # pre-compute mais rápido. Trade loop continua em sua TF própria (4h via timeframe_idx).
    physics_timeframe: str = "1h"
    # Fase 0 2026-09-28: FUNDING de perpetuos, modelado no backtest.
    #
    # Perp cobra funding a cada 8h. Historicamente o premio e POSITIVO (longs
    # pagam shorts) na faixa de 0,01% a 0,07% por 8h. Em 0,01%/8h isso e ~11%
    # ao ano; em 0,07%/8h, ~77% ao ano — ordens de magnitude acima do fee drag
    # medido na v2 (0,5-7,6%/ano no turnover reduzido). E estava TOTALMENTE
    # fora do backtest: posicoes long de dias pagavam zero.
    #
    # Modelo: taxa constante, cobrada pro-rata das horas em posicao, sobre o
    # NOTIONAL. Long paga, short recebe. Uma constante e um modelo, nao a
    # realidade — o refinamento e baixar o funding_history da exchange e usar
    # a serie real. Default no piso conservador da faixa observada.
    funding_rate_8h: float = 0.0001          # 0,01% por 8h (~11%/ano em long)
    funding_enabled: bool = True

    # v2: turnover penalty no fitness (penaliza N trades acima do alvo)
    target_trades_per_year: int = 360       # ~30/mês = baixa frequência
    turnover_penalty_alpha: float = 0.002   # tune
    # v2: defaults da nova evolução
    evolution_days_default: int = 730       # 2 anos
    validation_mode: str = "random"         # alternating | random
    validation_folds: int = 8
    validation_purge_days: int = 3

    # Logging
    log_level: str = "INFO"
    log_dir: str = "logs"

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def _get_settings() -> Settings:
    """Carrega settings do .env mais próximo com limpeza rigorosa."""
    root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    env_path = os.path.join(root_dir, ".env")
    
    s = None
    if os.path.exists(env_path):
        s = Settings(_env_file=env_path, _env_file_encoding="utf-8")
    else:
        s = Settings()
    
    # Limpeza final de strings críticas
    s.secret_key = s.secret_key.strip().replace('"', '').replace("'", "")
    s.database_url = s.database_url.strip()

    # Warnings de seguranca
    env = os.environ.get("ENV", "dev").lower()
    if env not in ("dev", "development", "test"):
        if "localhost" in s.cors_origins:
            _logger.warning("CORS contem 'localhost' em producao. Configure CORS_ORIGINS no .env")
        if s.secret_key == "dev-secret-key-change-in-production-min-32-chars!":
            _logger.warning("SECRET_KEY padrao detectada em producao. Altere no .env")

    return s


settings = _get_settings()


# ---------------------------------------------------------------------------
# Fernet encryption para API keys
# ---------------------------------------------------------------------------

def _get_cipher() -> Optional[Fernet]:
    """Retorna instância Fernet se encryption_key estiver configurada."""
    key = settings.encryption_key
    if not key:
        return None
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except Exception:
        return None


_cipher = _get_cipher()


def encrypt_api_key(plaintext: str) -> str:
    """Criptografa uma API key com Fernet. Retorna base64 string."""
    if not _cipher:
        if os.environ.get("ENV", "dev").lower() not in ("dev", "development", "test"):
            raise RuntimeError(
                "ENCRYPTION_KEY obrigatoria em producao. "
                "Gere uma com: python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
            )
        return plaintext  # Fallback dev-only
    return _cipher.encrypt(plaintext.encode()).decode()


def decrypt_api_key(ciphertext: str) -> str:
    """Descriptografa uma API key. Retorna plaintext.

    SEC-01 fix (2026-04-16):
      Previously the except branch returned `ciphertext` unchanged, silently
      masking decryption failures. In production this could mean the Bybit
      client receives garbled ciphertext as if it were a real key — the
      exchange rejects it, but the ciphertext may land in logs, exceptions
      or monitoring, leaking the encrypted credential. Now we:
        - in production: raise RuntimeError (fail closed, no leak)
        - in dev/test: log a WARNING and return input (legacy unencrypted keys)
    """
    env = os.environ.get("ENV", "dev").lower()
    is_prod = env not in ("dev", "development", "test")

    if not _cipher:
        if is_prod:
            raise RuntimeError("ENCRYPTION_KEY obrigatoria em producao.")
        _logger.warning(
            "decrypt_api_key: cipher not configured; returning input as-is (dev mode)."
        )
        return ciphertext
    try:
        return _cipher.decrypt(ciphertext.encode()).decode()
    except Exception as e:
        if is_prod:
            # Fail loudly — never hand back potentially-encrypted text as
            # if it were a valid plaintext credential.
            raise RuntimeError(
                f"decrypt_api_key failed in production (refusing silent fallback): {type(e).__name__}"
            ) from e
        _logger.warning(
            "decrypt_api_key: decryption failed (legacy unencrypted key?); "
            "returning input as-is in dev mode: %s", type(e).__name__,
        )
        return ciphertext


def generate_encryption_key() -> str:
    """Gera uma nova Fernet key (útil para setup inicial)."""
    return Fernet.generate_key().decode()
