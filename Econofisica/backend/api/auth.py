"""
Autenticação JWT para a API.

Endpoints:
  POST /api/auth/token — gera JWT (login simples com secret_key)
  GET /api/auth/verify — verifica token

Dependência:
  verify_token — protege endpoints que requerem autenticação
"""
import hmac
import logging
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel

from backend.config.settings import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

security = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------

def create_token(subject: str = "admin", expires_minutes: int = None) -> str:
    """Cria um JWT token."""
    exp = expires_minutes or settings.jwt_expire_minutes
    payload = {
        "sub": subject,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=exp),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> Optional[dict]:
    """Decodifica e valida um JWT token."""
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None


# ---------------------------------------------------------------------------
# Dependency para proteger endpoints
# ---------------------------------------------------------------------------

async def verify_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    """
    Dependency do FastAPI para verificar JWT.

    Se o token não estiver presente ou for inválido, retorna 401.
    Em modo dev (secret_key padrão), aceita requests sem token.
    """
    # Dev mode: se secret_key for o padrão, não exige token
    if settings.secret_key == "dev-secret-key-change-in-production-min-32-chars!":
        return {"sub": "dev", "mode": "dev"}

    if not credentials:
        raise HTTPException(status_code=401, detail="Token não fornecido")

    payload = decode_token(credentials.credentials)
    if not payload:
        raise HTTPException(status_code=401, detail="Token inválido ou expirado")

    return payload


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

class TokenRequest(BaseModel):
    secret: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


# ---------------------------------------------------------------------------
# Rate limiting (in-memory)
# ---------------------------------------------------------------------------

_login_attempts: dict = defaultdict(list)
_RATE_LIMIT_MAX = 5
_RATE_LIMIT_WINDOW = 300  # 5 minutos


def _check_rate_limit(ip: str):
    now = time.time()
    _login_attempts[ip] = [t for t in _login_attempts[ip] if now - t < _RATE_LIMIT_WINDOW]
    if len(_login_attempts[ip]) >= _RATE_LIMIT_MAX:
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde 5 minutos.")
    _login_attempts[ip].append(now)


@router.post("/token", response_model=TokenResponse)
async def get_token(req: TokenRequest, request: Request):
    """
    Gera um JWT token.
    """
    _check_rate_limit(request.client.host if request.client else "unknown")

    sent_secret = req.secret.strip()
    config_secret = settings.secret_key.strip()

    if not hmac.compare_digest(sent_secret.encode(), config_secret.encode()):
        logger.warning("Falha de login: secret invalido")
        raise HTTPException(status_code=401, detail="Secret inválido")

    token = create_token()
    return TokenResponse(
        access_token=token,
        expires_in=settings.jwt_expire_minutes * 60,
    )


@router.get("/verify")
async def verify(payload: dict = Depends(verify_token)):
    """Verifica se o token é válido."""
    return {"valid": True, "subject": payload.get("sub")}
