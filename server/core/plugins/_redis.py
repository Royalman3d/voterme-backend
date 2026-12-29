from redis import Redis

from core.settings import SETTINGS


upstash_redis = Redis.from_url(
    str(SETTINGS.REDIS_URL),
    socket_timeout=5,
    socket_connect_timeout=5,
)