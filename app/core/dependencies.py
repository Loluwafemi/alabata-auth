### app/core/dependencies.py
from redis.asyncio import Redis, from_url
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import get_settings

settings = get_settings()

# Single shared Redis client, reused across warm serverless invocations.
# Fresh connections are cheap enough on cold starts; redis-py pools internally.
_redis_client: Redis | None = None


def get_redis() -> Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = from_url(settings.redis_url, decode_responses=True)
    return _redis_client


limiter = Limiter(key_func=get_remote_address)