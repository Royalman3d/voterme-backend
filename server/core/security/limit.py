from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address

from core.handler.contract_errors import error_response
from core.settings import SETTINGS

# Uses request.client.host via SlowAPI's get_remote_address.
# When deployed behind a reverse proxy or load balancer, start Uvicorn with
# `--proxy-headers --forwarded-allow-ips=<trusted-proxy-ips>` so the ASGI server
# resolves the real client IP safely instead of trusting arbitrary X-Forwarded-For headers.
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["60/minute"],
    storage_uri=str(SETTINGS.REDIS_URL),
    key_prefix="voterme",
)


def rate_limit_error(request, exc):
    # Preserve SlowAPI-generated rate-limit headers.
    original = _rate_limit_exceeded_handler(request, exc)
    headers = {k: v for k, v in original.headers.items()
               if k.lower() not in {"content-length", "content-type"}}
    return error_response(429, "RATE_LIMIT_EXCEEDED", headers)