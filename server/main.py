from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from api import APIRoute
from core.settings import SETTINGS
from core.security.limit import rate_limit_error, limiter
from core.middleware.anonymous import AnonymousTokenMiddleware
from core.handler import register_handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("VoterMe API starting up!")

    try:
        yield
    finally:
        print("VoterMe API shutting down!")


app = FastAPI(
    title="VoterMe API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None if SETTINGS.IN_PROD else "/docs",
    redoc_url=None if SETTINGS.IN_PROD else "/redoc",
    openapi_url=None if SETTINGS.IN_PROD else "/openapi.json",
)

# Exception handlers
register_handlers(app)

app.state.limiter = limiter

app.add_exception_handler(RateLimitExceeded, rate_limit_error)

# Middleware
app.add_middleware(AnonymousTokenMiddleware)
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[SETTINGS.FRONTEND],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"]
)

# Routes
app.include_router(APIRoute, prefix="/api")