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
    max_global_drawdown_pct: float = 20.0  # Kill-switch se soma de DD > 20%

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
    """Descriptografa uma API key. Retorna plaintext."""
    if not _cipher:
        if os.environ.get("ENV", "dev").lower() not in ("dev", "development", "test"):
            raise RuntimeError("ENCRYPTION_KEY obrigatoria em producao.")
        return ciphertext
    try:
        return _cipher.decrypt(ciphertext.encode()).decode()
    except Exception:
        return ciphertext  # Fallback se não for texto criptografado


def generate_encryption_key() -> str:
    """Gera uma nova Fernet key (útil para setup inicial)."""
    return Fernet.generate_key().decode()
