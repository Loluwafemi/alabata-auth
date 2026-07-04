### app/config.py
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Telegram
    bot_token: str
    api_id: int
    api_hash: str
    telegram_webhook_secret: str

    # Storage
    redis_url: str

    # Security
    api_secret_key: str
    session_encryption_key: str

    # Sessions
    session_expiry_days: int = 30

    # Outbound webhooks
    webhook_url: str | None = None
    webhook_secret: str | None = None

    # Rate limiting
    rate_limit_create_session: str = "5/minute"
    rate_limit_verify_otp: str = "10/minute"
    rate_limit_bot_webhook: str = "30/minute"

    # Misc
    environment: str = "production"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()