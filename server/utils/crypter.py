import hashlib
import hmac
from uuid import UUID

from core.settings import SETTINGS


def hash_anonymous_token(token: UUID) -> str:
    return hmac.new(
        SETTINGS.ANT_XTOKEN_PEPPER.encode("utf-8"),
        str(token).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()