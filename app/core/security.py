### app/core/security.py
import hashlib
import hmac
from cryptography.fernet import Fernet
from fastapi import Header, HTTPException, status

from app.config import get_settings

settings = get_settings()

try:
    _fernet = Fernet(settings.session_encryption_key.encode())
except Exception as exc:  # invalid/missing Fernet key
    raise ValueError(
        "SESSION_ENCRYPTION_KEY is not a valid Fernet key. Generate one with:\n"
        '  python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"\n'
        "and set it in your .env file."
    ) from exc


def encrypt_session_string(raw: str) -> str:
    return _fernet.encrypt(raw.encode()).decode()


def decrypt_session_string(token: str) -> str:
    return _fernet.decrypt(token.encode()).decode()


async def require_api_key(x_api_key: str = Header(default=None, alias="X-API-Key")) -> None:
    """Dependency: guards all non-public REST endpoints.

    Upgrade path: swap for OAuth2/JWT bearer auth (fastapi.security.OAuth2PasswordBearer)
    once multi-tenant / user-scoped REST access (not just bot access) is needed.
    """
    if not x_api_key or not hmac.compare_digest(x_api_key, settings.api_secret_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API key",
        )


async def require_telegram_secret(
    x_telegram_bot_api_secret_token: str = Header(default=None),
) -> None:
    """Validates Telegram's secret_token header set via setWebhook(secret_token=...).

    This is the authenticity check for the /bot-webhook route in place of relying on
    URL obscurity alone.
    """
    if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
        x_telegram_bot_api_secret_token, settings.telegram_webhook_secret
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret token")


def sign_payload(payload: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()