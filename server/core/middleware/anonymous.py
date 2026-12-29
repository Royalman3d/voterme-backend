from hashlib import sha256
from uuid import UUID, uuid4

from itsdangerous import BadData, URLSafeTimedSerializer
from starlette.requests import Request
from starlette.types import ASGIApp, Scope, Receive, Send
from starlette.datastructures import MutableHeaders
from starlette.responses import Response

from core.handler._http import sign_anonymous_token
from core.settings import SETTINGS


_serializer = URLSafeTimedSerializer(
    secret_key=SETTINGS.ANT_XTOKEN_PEPPER,
    salt=SETTINGS.ANT_XSALT,
    signer_kwargs={"digest_method": sha256},
)


def sign_anonymous_id(
    anonymous_id: UUID | None = None,
) -> str:
    return _serializer.dumps(str(anonymous_id or uuid4()))


def verify_anonymous_token(token: str) -> UUID | None:
    try:
        payload = _serializer.loads(
            token,
            max_age=SETTINGS.COMMON_MAX_AGE,
        )

        if not isinstance(payload, str):
            return None

        return UUID(payload)

    except (BadData, ValueError, TypeError):
        return None


class AnonymousTokenMiddleware:
    """
    Provides a persistent anonymous identity for HTTP requests.

    Request state:
        anonymous_id: UUID
        anonymous_token_fresh: bool

    Cookies are issued only when missing, invalid or expired.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:

        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)

        if request.method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        raw_token = request.cookies.get(
            SETTINGS.ANONYMOUS_TK_NAME
        )

        existing_id = (
            verify_anonymous_token(raw_token)
            if raw_token
            else None
        )

        needs_new_cookie = existing_id is None
        anonymous_id = existing_id or uuid4()

        request.state.anonymous_id = anonymous_id
        request.state.anonymous_token_fresh = needs_new_cookie

        if not needs_new_cookie:
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                token = sign_anonymous_id(anonymous_id)

                cookie_response = Response()
                sign_anonymous_token(cookie_response, token)

                headers = MutableHeaders(scope=message)

                for key, value in cookie_response.raw_headers:
                    if key.lower() == b"set-cookie":
                        headers.append(
                            "set-cookie",
                            value.decode("latin-1"),
                        )

            await send(message)

        await self.app(scope, receive, send_wrapper)