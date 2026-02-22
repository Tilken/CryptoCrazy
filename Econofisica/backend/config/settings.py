"""
Configurações centralizadas via pydantic-settings + .env.

Uso:
  from backend.config.settings import settings
  print(settings.database_url)
"""
import os
from typing import Optional
from pydantic_settings import BaseSettings
from cryptography.fernet import Fernet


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
    """Carrega settings do .env mais próximo."""
    # Caminho absoluto da raiz do projeto (Econofisica)
    # settings.py está em Econofisica/backend/config/
    # Então voltamos 2 níveis
    root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    env_path = os.path.join(root_dir, ".env")
    
    if os.path.exists(env_path):
        # Passa o caminho absoluto explicitamente para o Settings
        return Settings(_env_file=env_path, _env_file_encoding="utf-8")
    
    return Settings()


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
        return plaintext  # Fallback sem criptografia (dev mode)
    return _cipher.encrypt(plaintext.encode()).decode()


def decrypt_api_key(ciphertext: str) -> str:
    """Descriptografa uma API key. Retorna plaintext."""
    if not _cipher:
        return ciphertext
    try:
        return _cipher.decrypt(ciphertext.encode()).decode()
    except Exception:
        return ciphertext  # Fallback se não for texto criptografado


def generate_encryption_key() -> str:
    """Gera uma nova Fernet key (útil para setup inicial)."""
    return Fernet.generate_key().decode()
