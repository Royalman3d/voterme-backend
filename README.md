# VoterMe Backend (`backend/`)

FastAPI REST API powering **VoterMe**: authentication & Redis-backed sessions, public and private polls, invite-only voter rolls, HMAC-anonymized and identified voting, rate limiting, and owner-namespaced Cloudinary media uploads.

> **New to code?** Start with [The Backend in Plain English](#the-backend-in-plain-english) below, or read the full non-technical product guide in [../README.md](../README.md).
> **Engineer?** Everything below documents every verified route, controller, middleware, schema, Redis key, JWT rule, Supabase RPC, bug, and security finding in `backend/server/`.

---

## Contents

- [The Backend in Plain English](#the-backend-in-plain-english)
- [Repository Layout](#repository-layout)
- [Technology Stack & Requirements](#technology-stack--requirements)
- [Configuration (`server/core/settings.py`)](#configuration-servercoresettingspy)
- [Running Locally](#running-locally)
- [Architecture & Request Pipeline](#architecture--request-pipeline)
- [Sessions, JWTs & Anonymous Tracking](#sessions-jwts--anonymous-tracking)
- [Complete REST API Reference (32 Endpoints)](#complete-rest-api-reference-32-endpoints)
- [Controllers & Database Layer](#controllers--database-layer)
- [Plugins & External Services](#plugins--external-services)
- [Schemas, Enums & Utilities](#schemas-enums--utilities)
- [Verified Bugs, Security Issues & Validation Gaps](#verified-bugs-security-issues--validation-gaps)
- [Dead / Unused Code](#dead--unused-code)
- [Historical Checklist](#historical-checklist)

---

## The Backend in Plain English

If the website is the front lobby where people click buttons, **this backend is the secure back office**. Every time someone logs in, creates a poll, uploads a photo, or casts a ballot, the request comes through this server's front desk:

1. **The Doorman (CORS & Rate Limiter):** Only allows approved websites (`localhost:3000`, `localhost:5173`) to talk to the server, and limits how fast any single internet address can knock (60 requests per minute normally; only **2 per minute** when unlocking a secret private poll).
2. **The Ticket Desk (Anonymous Tracking):** If a visitor isn't signed in, they automatically get a signed, tamper-proof guest wristband (`ant_xtk`). When they vote anonymously, the server scrambles that wristband ID into a one-way fingerprint before handing it to the database so the raw wristband value is never stored beside a vote.
3. **The Vault Clerk (Sessions & Auth):** When someone signs in, the server locks their real database login tokens inside a fast memory vault (Redis) and gives the browser a random, unreadable-by-scripts cookie (`voterme_session`). Whenever a token is about to expire, the clerk carefully refreshes it once—even if two requests arrive at the exact same moment.
4. **The Filing Clerks (Controllers):** Six specialists handle accounts (`Auth`), profiles (`UserProfile`), public/private polls (`Poll` / `PrivatePoll`), choices (`Option` — currently mostly unused), and ballots (`Vote`).
5. **The Safety Deposit Box (Database & Photos):** Almost all sensitive work—checking credentials, counting votes, enforcing one-vote-per-person—is executed inside locked PostgreSQL database recipes (RPCs) with Row-Level Security (RLS). Images go through strict size and real-file-type checks before entering a private, per-user folder in Cloudinary.
6. **The Redactor (Error Handling):** If something breaks internally, the server logs technical clues safely and sends the browser a clean, generic message instead of exposing private database internals.

---

## Repository Layout

```text
backend/
├── .python-version              # 3.13
├── .gitignore                   # Ignores .env*, .venv, __pycache__, *.py[cod]
├── main.py                      # UNUSED uv scaffold ("Hello from backend!")
├── pyproject.toml               # Dependencies (uv)
├── uv.lock                      # Locked dependency graph
├── README.md                    # This handbook
└── server/                      # Actual application package (bare imports relative to server/)
    ├── __init__.py              # Empty
    ├── main.py                  # FastAPI app, lifespan, middleware (LIFO), CORS, routers
    ├── api/
    │   ├── __init__.py          # APIRoute (prefix="/v1") composing all REST routers
    │   ├── routes/
    │   │   ├── auth.py          # /auth (8 endpoints)
    │   │   ├── polls.py         # /polls (9 endpoints + mounts privatePoll under /private)
    │   │   ├── privatePoll.py   # /polls/private (5 endpoints)
    │   │   ├── user.py          # /users (5 endpoints)
    │   │   ├── utilities.py     # /utility/uploads (2 endpoints)
    │   │   └── votes.py         # /polls/{poll_id}/{vote,check} (3 endpoints)
    │   └── websockets/
    │       ├── analytics.py     # UNMOUNTED empty AnalyticsRouter
    │       └── feeds.py         # Empty file (0 bytes)
    ├── controller/
    │   ├── authController.py
    │   ├── optionController.py  # Almost entirely unused
    │   ├── pollController.py    # PollController + PrivatePollController
    │   ├── userProfileController.py
    │   └── voteController.py
    ├── core/
    │   ├── settings.py          # Loads .env via dotenv; validates required vars at import
    │   ├── dependencies/
    │   │   ├── auth.py          # AuthContext, get_auth_context, get_required_auth_context, get_current_user
    │   │   └── jwks.py          # UNUSED legacy JWT decoder
    │   ├── handler/
    │   │   ├── __init__.py      # register_handlers(app)
    │   │   ├── _http.py         # Cookie sign/clear helpers & _auth_required(ctx)
    │   │   ├── contract_errors.py # Global FastAPI/Starlette/Pydantic/PostgREST handlers
    │   │   ├── exceptions.py    # ApplicationExceptions, NotFound, ClientSideError, ServerSideError
    │   │   ├── factory.py       # Per-request controller factory functions
    │   │   └── rpc.py           # one_row, rows, poll_id_from_rpc, rpc_error SQLSTATE mapping
    │   ├── middleware/
    │   │   └── anonymous.py     # AnonymousTokenMiddleware (ant_xtk signed cookie)
    │   ├── plugins/
    │   │   ├── _cloudinary.py   # Owner-namespaced image upload/delete
    │   │   ├── _redis.py        # Sync redis.Redis client (named upstash_redis)
    │   │   └── _supabase.py     # Fresh Supabase client factories per call
    │   └── security/
    │       ├── jwts.py          # ACTIVE ES256 JWKS verifier (lifespan=600s, timeout=5s)
    │       ├── limit.py         # SlowAPI Limiter (60/min default, Redis storage)
    │       └── sessions.py      # Redis sessions, distributed refresh lock, cookie helpers
    ├── schemas/
    │   ├── polls.py
    │   ├── user_profile.py
    │   ├── votes.py
    │   └── payload/
    │       ├── auth.py
    │       ├── context.py       # UNUSED CONTROLLER enum
    │       ├── error.py         # ValidationIssue, ErrorMessage
    │       ├── password_reset.py
    │       └── uploads.py
    └── utils/
        ├── constants.py         # _PUBLIC_STATUSES, VOTE_ERRORS, MAX_IMAGE_BYTES, ALLOWED_TYPES
        ├── crypter.py           # hash_anonymous_token (HMAC-SHA256)
        └── helpers.py           # normalize_username, strip_full_name, generate_invite_code, detect_image_type
```

---

## Technology Stack & Requirements

From [pyproject.toml](pyproject.toml) (no test suite, Dockerfile, or Makefile exists):

| Package | Constraint | Role |
|---|---|---|
| Python | `>=3.13` (`.python-version`: `3.13`) | Runtime |
| `fastapi[standard]` | `>=0.168.0` | ASGI web framework, Pydantic v2, CLI |
| `supabase` | `>=2.33.0` | Supabase Auth, PostgREST, PostgreSQL RPCs |
| `redis` | `>=8.2.1` | Session store, refresh distributed locks, SlowAPI backend |
| `slowapi` | `>=0.1.10` | Rate limiting middleware & decorators |
| `pyjwt[crypto]` | `>=2.15.1` | ES256 JWT validation & JWKS fetching |
| `itsdangerous` | `>=2.2.0` | Signed timed `ant_xtk` cookies |
| `cloudinary` | `>=1.46.3` | Cover & avatar image storage |
| `python-dotenv` | `>=1.2.4` | `.env` loading at import time |
| `python-multipart` | `>=0.0.33` | Multipart file uploads |
| `python-dateutil` | `>=4.0.0` | **Unused** in `server/` |

---

## Configuration (`server/core/settings.py`)

[server/core/settings.py](server/core/settings.py) runs `load_dotenv()` at class-definition time inside `class SETTINGS()` and raises `ValueError` immediately at import if required variables are missing.

| Env Variable | Attribute | Required | Default | Notes |
|---|---|---|---|---|
| `SUPABASE_URL` | `SETTINGS.SB_URL` | Yes | — | Derives JWT `ISSUER = {SB_URL}/auth/v1` and JWKS URL |
| `SUPABASE_KEY` | `SETTINGS.SB_KEY` | Yes | — | Privileged **service-role** key |
| `SUPABASE_PB_KEY` | `SETTINGS.SB_PB` | Yes | — | Publishable / anon key |
| `REDIS_URL` | `SETTINGS.REDIS_URL` | Yes | — | Used by both `upstash_redis` and SlowAPI `Limiter` |
| `CLOUDINARY_CLOUD_NAME` | `SETTINGS.CLOUDINARY_CLOUD_NAME` | Yes | — | Cloudinary account |
| `CLOUDINARY_API_KEY` | `SETTINGS.CLOUDINARY_API_KEY` | Yes | — | Cloudinary API key |
| `CLOUDINARY_API_SECRET` | `SETTINGS.CLOUDINARY_API_SECRET` | Yes | — | Cloudinary API secret |
| `ANT_XTOKEN_PEPPER` | `SETTINGS.ANT_XTOKEN_PEPPER` | Yes | — | Reused for **both** `ant_xtk` signing and HMAC-SHA256 hashing |
| `ANT_XSALT` | `SETTINGS.ANT_XSALT` | Yes | — | Salt for `URLSafeTimedSerializer` |
| `REFRESH_MAX_AGE` | `SETTINGS.REFRESH_MAX_AGE` | No | `43200` | Session TTL / cookie max age (seconds). Accepts negative ints (unvalidated) |
| `COMMON_MAX_AGE` | `SETTINGS.COMMON_MAX_AGE` | No | `43200` | `ant_xtk` max age (seconds). `0` raises `ValueError`; negative ints accepted |
| `PRODUCTION` | `SETTINGS.IN_PROD` | No | `False` | `strip().lower() in ("1", "true", "yes")` |

**Hardcoded cookie names:** `SES_NAME = "voterme_session"`, `ANONYMOUS_TK_NAME = "ant_xtk"`, `REF_NAME = "rftoken"` (legacy — only cleared on logout/password-reset).

---

## Running Locally

```bash
uv sync
uv run uvicorn main:app --app-dir server --reload
# Alternative:
uv run fastapi dev server/main.py
```

- Effective API base URL: `http://127.0.0.1:8000/api/v1`
- OpenAPI docs: `http://127.0.0.1:8000/docs`
- `server/main.py` uses bare imports (`from api import APIRoute`, `from core.settings import SETTINGS`), so `server/` must be on `PYTHONPATH` (handled by `--app-dir server`). Do **not** run `backend/main.py`.

---

## Architecture & Request Pipeline

### Middleware Order (LIFO — Last Added Is Outermost)

In [server/main.py](server/main.py#L39-L51), middleware is registered bottom-up:

```mermaid
flowchart LR
    Req["Incoming Request"] --> CORS["CORSMiddleware\n(localhost:5173, localhost:3000,\ncredentials=True)"]
    CORS --> Slow["SlowAPIMiddleware\n(60/min default, Redis\nkey_prefix='voterme')"]
    Slow --> Anon["AnonymousTokenMiddleware\n(reads/mints ant_xtk cookie;\nsets request.state.anonymous_id)"]
    Anon --> Route["FastAPI Route + Dependencies"]
    Route --> AnonOut["Append Set-Cookie: ant_xtk\n(if fresh)"]
    AnonOut --> SlowOut["Attach rate-limit headers"]
    SlowOut --> CORSOut["Attach CORS headers"]
    CORSOut --> Res["Response"]
```

- `OPTIONS` preflights stop at `CORSMiddleware` and bypass SlowAPI and `AnonymousTokenMiddleware`.
- Rate-limited requests (`429`) short-circuit before `AnonymousTokenMiddleware` runs.
- `CORSMiddleware` hardcodes `allow_origins=["http://localhost:5173", "http://localhost:3000"]`, `allow_methods=["*"]`, `allow_headers=["*"]`, `allow_credentials=True`, with **no `expose_headers`**.
- `lifespan` (`server/main.py:15-22`) only prints startup/shutdown messages; Redis, Supabase, and Cloudinary initialize at module import time.

### Global Error Handling & Envelope

Registered by `register_handlers(app)` (`core/handler/contract_errors.py`) plus `RateLimitExceeded` (`core/security/limit.py`). Every error returns:

```json
{
  "detail": "string | [{ loc: [...], msg: '...', type: '...' }]",
  "datestamp": "2026-12-25T12:00:00.000000+00:00"
}
```

| Exception | HTTP Status | `detail` Behavior |
|---|---|---|
| `RequestValidationError` | `422` | List of `ValidationIssue(loc, msg, type)` |
| `ValidationError` / `ResponseValidationError` | `500` | `"INVALID_SERVER_RESPONSE"` (logs `(loc, type)` only) |
| `StarletteHTTPException` | `exc.status_code` | Preserves headers; masks `>=500` to `"SERVER_OPERATION_FAILED"` unless in allowlist `{"SESSION_SERVICE_UNAVAILABLE", "VOTE_SERVICE_UNAVAILABLE", "DATABASE_OPERATION_FAILED", "AUTH_USER_MISSING"}` |
| `ApplicationExceptions` | `exc.status` | Masks `>=500` to `"SERVER_OPERATION_FAILED"`, else `exc.message` |
| `PostgrestAPIError` | via `rpc_error()` | Mapped by SQLSTATE (below) |
| `RateLimitExceeded` | `429` | `"RATE_LIMIT_EXCEEDED"` (preserves SlowAPI headers minus `content-length`/`content-type`) |
| Unhandled `Exception` | `500` | `"INTERNAL_SERVER_ERROR"` (logs class name only) |

**SQLSTATE mapping (`core/handler/rpc.py` vs `utils/constants.py`):**

| SQLSTATE | `rpc_error()` Status | `VOTE_ERRORS` Code (`VoteRouter`) |
|---|---|---|
| `P0002` | `404` | `404 POLL_NOT_FOUND` |
| `42501` | `403` | `403 POLL_NOT_ACCESSIBLE` |
| `23505` | `409` | `409 VOTE_ALREADY_RECORDED` |
| `55000` | `409` | `409 POLL_NOT_OPEN` |
| `22023` | `422` | `422 INVALID_VOTE_REQUEST` |
| `57014` | `503` | `503 VOTE_SERVICE_UNAVAILABLE` |
| `55P03` | `503` | **Missing** (falls back to `500`!) |
| Other | `500` (masked) | `500 VOTE_SERVICE_UNAVAILABLE` / fallback |

### Router Composition

[server/api/\_\_init\_\_.py](server/api/__init__.py) creates `APIRoute = APIRouter(prefix="/v1")`, mounted at `/api` in [server/main.py](server/main.py#L54) (effective prefix `/api/v1`):
- `AuthRouter` (`/auth`)
- `UserRouter` (`/users`)
- `PollRouter` (`/polls` — includes `PrivatePollRouter` at `/private` **before** `/{poll_id}` so `/polls/private/*` never collides)
- `UtilityRouter` (`/utility`)
- `VoteRouter` (`/polls`)
- Unmounted stubs: `websockets/analytics.py` (empty `AnalyticsRouter`), `websockets/feeds.py` (0 bytes).

---

## Sessions, JWTs & Anonymous Tracking

### Redis-Backed Sessions (`core/security/sessions.py`)

Browsers never receive Supabase access or refresh tokens directly.

- **Key format:** `voterme:session:{sha256(session_id).hexdigest()}`
- **Stored JSON:** `{"access_token": "...", "refresh_token": "...", "expires_at": <unix_int>}`
- **TTL:** `SESSION_TTL = SETTINGS.REFRESH_MAX_AGE` (default `43200` s / 12 h) — **absolute** (`keepttl=True` on refresh).
- **Cookie:** `voterme_session` — `HttpOnly`, `Secure=SETTINGS.IN_PROD`, `SameSite=Lax`, `Max-Age=SESSION_TTL`, `Path=/`, with `Cache-Control: no-store`.
- **`create_session`**: Generates `secrets.token_urlsafe(32)`, verifies JWT via `verify_access_token` to extract `exp`, stores in Redis, sets cookie.
- **`resolve_access_token`**:
  - Fast path: returns cached `access_token` if `expires_at > now + 30`.
  - Refresh path: acquires distributed lock `{session_key}:refresh` (`timeout=60s`, `blocking_timeout=5s`), double-checks Redis, calls `get_supabase_auth().auth.refresh_session(refresh_token)`.
  - Known revoked `AuthApiError.code` values (`refresh_token_not_found`, `refresh_token_already_used`, `session_not_found`, `session_expired`, `user_not_found`) delete the Redis key and raise `401 SESSION_EXPIRED`.
  - Other `AuthApiError`/`AuthError`/missing session/`RedisError` (including lock timeout) raise `503 SESSION_SERVICE_UNAVAILABLE`.
  - Persists refreshed tokens using `redis.set(key, ..., xx=True, keepttl=True)` so concurrent logout can never be resurrected (`not saved` → `401 SESSION_EXPIRED`).
- **`destroy_session`**: Acquires `{key}:refresh` lock, atomically runs `redis.getdel(key)`, deletes cookie (omits `secure`/`httponly`/`samesite`), sets `Cache-Control: no-store`. Lock failure raises `503` without clearing cookie.

### JWT Verification (`core/security/jwts.py`)

- `ISSUER = f"{SB_URL.rstrip('/')}/auth/v1"`
- `JWKS_URL = f"{ISSUER}/.well-known/jwks.json"`
- `PyJWKClient(JWKS_URL, cache_jwk_set=True, lifespan=600, timeout=5)`
- Verifies `algorithms=["ES256"]`, `audience="authenticated"`, `issuer=ISSUER`, `options={"require": ["exp", "sub", "iss", "aud"]}`.
- `PyJWKClientConnectionError` → `503`; `InvalidTokenError`/`PyJWKClientError` → `401` with `WWW-Authenticate: Bearer`.
- *(Note: `core/dependencies/jwks.py` is an older, unused verifier lacking issuer check, lifespan, and timeout.)*

### Auth Dependencies (`core/dependencies/auth.py`)

- **`AuthContext`** (frozen dataclass): `user: UserOut | None`, `access_token: str | None`, `client: Client`, `anonymous_id: UUID | None`, property `is_guest`.
- **`get_auth_context`**: If `voterme_session` is absent → guest context (`get_supabase_guest()`). If present → `resolve_access_token` → `_authenticate` (checks `role == "authenticated"` and valid UUID `sub`) → `get_supabase_for_user(token)`. On `401`, does **not** fall back to guest; clears `voterme_session` with full flags (`path="/"`, `secure=IN_PROD`, `httponly=True`, `samesite="lax"`) and raises `401 SESSION_EXPIRED`.
- **`get_required_auth_context`**: Raises `401` if `auth.is_guest`.
- **`get_current_user`**: Depends on `get_required_auth_context`; queries `user_profile` via user-scoped client (`profile=None` if missing or `None` response).

### Anonymous Tracking (`core/middleware/anonymous.py` & `utils/crypter.py`)

- Serializer: `URLSafeTimedSerializer(secret_key=ANT_XTOKEN_PEPPER, salt=ANT_XSALT, signer_kwargs={"digest_method": sha256}, fallback_signers=[{"digest_method": sha1}])`.
- `max_age = SETTINGS.COMMON_MAX_AGE` (default `43200` s). Payload is a UUID string.
- If `ant_xtk` is missing, expired, or invalid → mints `uuid4()`, sets `request.state.anonymous_token_fresh = True`, and appends `Set-Cookie: ant_xtk=...` (`httponly=True`, `secure=IN_PROD`, `samesite="lax" if IN_PROD else "strict"`, `max_age=COMMON_MAX_AGE`, `path="/"`).
- Before sending to PostgreSQL RPCs, `hash_anonymous_token(uuid)` computes `HMAC-SHA256(ANT_XTOKEN_PEPPER, str(uuid)).hexdigest()`.

---

## Complete REST API Reference (32 Endpoints)

Default rate limit: **`60/minute`** per client IP (`get_remote_address`). Only endpoint #22 overrides it.

### Auth (`server/api/routes/auth.py`)

| # | Method | Full Path | Auth | Params / Body | Response / Status | Headers | Notes |
|---|---|---|---|---|---|---|---|
| 1 | `POST` | `/api/v1/auth/sign-up` | None | `SignupRequest` | `201 SessionResponse` or `202 SignupConfirmationResponse` | `Set-Cookie: voterme_session`, `Cache-Control: no-store` (201 only) | `500 AUTH_USER_MISSING` if `tokens.user is None`; 202 omits `no-store` |
| 2 | `POST` | `/api/v1/auth/login` | None | `LoginRequest` | `200 SessionResponse` | `Set-Cookie: voterme_session`, `Cache-Control: no-store` | Authenticates via Supabase; creates Redis session |
| 3 | `POST` | `/api/v1/auth/logout` | None | Cookie `voterme_session` | `204` | Deletes `voterme_session` & legacy `rftoken`, `no-store` | Calls `AuthController.logout` only if Redis session existed; keeps `ant_xtk` |
| 4 | `GET` | `/api/v1/auth/me` | `get_current_user` | — | `200 UserOut` | `Cache-Control: no-store` | Returns `profile=None` if row missing |
| 5 | `GET` | `/api/v1/auth` | `get_auth_context` | — | `200 AuthVisitResponse` | `Cache-Control: no-store` | `{authenticated: not ctx.is_guest}` |
| 6 | `GET` | `/api/v1/auth/check-username/{username}` | None | Path `username` | `200 UsernameAvailabilityResponse` | — | Normalizes (`400` on invalid); uses anon client (RLS caveat) |
| 7 | `POST` | `/api/v1/auth/forgot-password` | None | `ForgotPasswordRequest` (`extra="forbid"`) | `202 RecoveryRequestedResponse` | `Cache-Control: no-store` | Constant response whether email exists or not |
| 8 | `POST` | `/api/v1/auth/reset-password` | None | `ResetPasswordRequest` (`extra="forbid"`) | `204` | Clears legacy `rftoken`, `no-store` | Verifies OTP & updates password; does **not** purge Redis sessions |

### Polls (`server/api/routes/polls.py`)

| # | Method | Full Path | Auth | Params / Body | Response / Status | Headers | Notes |
|---|---|---|---|---|---|---|---|
| 9 | `GET` | `/api/v1/polls` | `get_auth_context` | Query: `limit` (1–100, default 20), `offset` (≥0) | `200 list[PollResults]` | — | RPC `list_polls_with_results` |
| 10 | `POST` | `/api/v1/polls` | `get_auth_context` (ctrl 401) | `PollCreate` | `201 PollCreateResponse` | `Cache-Control: no-store` | Branches on `private`: `PrivatePollController` vs `PollController` |
| 11 | `GET` | `/api/v1/polls/default` | `get_auth_context` | — | `200 PollResults` | — | Fetches **hardcoded poll ID `40`** |
| 12 | `GET` | `/api/v1/polls/me` | `get_auth_context` + `_auth_required` | Query: `limit` (1–100), `offset` (≥0), `status: PollStatus \| None` | `200 list[PollResults]` | — *(no `no-store`)* | RPC `get_polls_by_creator_id` |
| 13 | `GET` | `/api/v1/polls/creator/{creator_id}` | `get_auth_context` | Path `creator_id`; Query: `limit`, `offset`, `status` | `200 list[PollResults]` | — | Lists polls by creator UUID |
| 14 | `GET` | `/api/v1/polls/filter` | `get_auth_context` | Query: `creator_id`, `status`, `category` (≤100), `tags` (AND), `q` (≤100), `is_private`, `anonymous`, `opens_after`, `opens_before`, `limit`, `offset`, `order_by` (`created_at\|opens_at\|closes_at\|title`), `order_desc` (True) | `200 list[PollResults]` | — | Escapes `\`, `%`, `_` for `ilike`; batch RPC with N+1 fallback |
| 15 | `GET` | `/api/v1/polls/{poll_id}` | `get_auth_context` | Path `poll_id: int` (no `gt=0`) | `200 PollResults` | — | RPC `get_poll_with_results` |
| 16 | `PATCH` | `/api/v1/polls/{poll_id}` | `get_auth_context` (ctrl 401) | Path `poll_id`; `PollUpdate` | `200 PollRead` | — | `exclude_unset=True`; RPC `update_poll` |
| 17 | `DELETE` | `/api/v1/polls/{poll_id}` | `get_auth_context` (ctrl 401) | Path `poll_id` | `204` | — | Deletes from `poll` (`creator_id = user_id`), cascades options |

### Private Polls & Voter Roll (`server/api/routes/privatePoll.py`)

| # | Method | Full Path | Auth | Params / Body | Response / Status | Headers / Rate Limit | Notes |
|---|---|---|---|---|---|---|---|
| 18 | `GET` | `/api/v1/polls/private/{poll_id}/registrar` | `get_auth_context` (ctrl `_require_owner`) | Path `poll_id` | `200 list[PrivatePollExtension]` | `Cache-Control: no-store` | Lists `poll_allowed_users` ordered by `added_at ASC` |
| 19 | `DELETE` | `/api/v1/polls/private/{poll_id}/registrar` | `get_auth_context` (ctrl `_require_auth`) | Path `poll_id`; Body: `list[str]` (`min_length=1`) | `204` | — | Strips/dedups blanks; allows `["   "]` past Pydantic |
| 20 | `POST` | `/api/v1/polls/private/{poll_id}/register` | `get_auth_context` (ctrl `_require_auth`) | Path `poll_id`; Body: `list[CreatePrivatePollExtension]` | `200 CreatePrivatePollExtensionResponse` | `Cache-Control: no-store` | Bulk-adds eligible voters; returns `generated_codes` once |
| 21 | `POST` | `/api/v1/polls/private/{poll_id}/eligible-voter` | `get_auth_context` (ctrl `_require_auth`) | Path `poll_id`; Body: `CreatePrivatePollExtension` | `200 CreatePrivatePollExtensionResponse` | `Cache-Control: no-store` | Single-voter wrapper delegating to bulk |
| 22 | `POST` | `/api/v1/polls/private/{poll_id}/access` | `get_auth_context` | Path `poll_id`; Body: `PrivatePollAccess` | `200 PrivatePollAccessResponse` | `no-store` · **`2/minute`** | Unlocks `PrivateBallotRead` (no vote counts, no owner ID) |

### Users (`server/api/routes/user.py`)

| # | Method | Full Path | Auth | Params / Body | Response / Status | Headers | Notes |
|---|---|---|---|---|---|---|---|
| 23 | `GET` | `/api/v1/users/me` | `get_auth_context` (ctrl 401) | — | `200 UserProfileRead` | — *(no `no-store`)* | Reads own profile |
| 24 | `PATCH` | `/api/v1/users/me` | `get_auth_context` (ctrl 401) | `UserProfileUpdate` | `200 UserProfileRead` | — *(no `no-store`)* | Strips `role`; allows arbitrary `avatar_url`/`avatar_public_id` |
| 25 | `POST` | `/api/v1/users/me` | `get_auth_context` (ctrl 401) | `UserProfileCreate` | `201 UserProfileRead` | — | Does **not** strip `role` |
| 26 | `POST` | `/api/v1/users/me/set-avatar` | `get_auth_context` (ctrl 401) | Multipart `file: UploadFile` | `202 UserProfileRead` | — | `async`; validates magic bytes & ≤5 MB; orphans old avatar |
| 27 | `GET` | `/api/v1/users/by-username/{username}` | `get_auth_context` | Path `username` | `200 UserProfileRead` | — | Normalizes (`422` on invalid) |

### Utility Uploads (`server/api/routes/utilities.py`)

| # | Method | Full Path | Auth | Params / Body | Response / Status | Notes |
|---|---|---|---|---|---|---|
| 28 | `POST` | `/api/v1/utility/uploads` | `get_required_auth_context` + `_auth_required` | Multipart `file: UploadFile` | `200 UploadImageResponse` | Validates MIME, ≤5 MB, magic bytes; uploads via `upload_owned_image` in threadpool |
| 29 | `DELETE` | `/api/v1/utility/uploads/{public_id:path}` | `get_required_auth_context` + `_auth_required` | Path `public_id:path` | `200 DeleteImageResponse` | `delete_owned_image` in threadpool; `PermissionError` → `404` (no disclosure) |

### Votes (`server/api/routes/votes.py`)

| # | Method | Full Path | Auth | Params / Body | Response / Status | Headers | Notes |
|---|---|---|---|---|---|---|---|
| 30 | `GET` | `/api/v1/polls/{poll_id}/vote` | `get_auth_context` | Path `poll_id` | `200 list[PollOptionResult]` | — | RPC `get_poll_options_with_results` |
| 31 | `POST` | `/api/v1/polls/{poll_id}/vote` | `get_auth_context` | Path `poll_id`; `VoteCreate` | `201 VoteCastResponse` | — | Private if `idfx` & `code` (`votes=None`); else public with HMAC `anonymous_key_hash` |
| 32 | `GET` | `/api/v1/polls/{poll_id}/check` | `get_auth_context` | Path `poll_id` | `200 list[PollOptionResult] \| None` | — *(no `no-store`)* | Short-circuits to `None` if neither `user_id` nor `anonymous_id` present |

---

## Controllers & Database Layer

Instantiated per request via [server/core/handler/factory.py](server/core/handler/factory.py).

| Controller | File | Tables Queried | Supabase RPCs / External Calls | Notable Behavior / Caveats |
|---|---|---|---|---|
| `AuthController` | [authController.py](server/controller/authController.py) | `user_profile` | `sign_in_with_password`, `sign_up`, `reset_password_for_email`, `verify_otp`, `update_user`, `refresh_session`, `admin.auth.admin.sign_out` | Isolated `_recovery_client()` (`auto_refresh_token=False, persist_session=False`); `signup` collapses all `AuthApiError` to `409`; `reset_password` leaves Redis sessions live; unused `refresh()` raises `404` on error; `is_username_available` uses anon client |
| `UserProfileController` | [userProfileController.py](server/controller/userProfileController.py) | `user_profile` | `upload_owned_image`, `delete_owned_image` | `update_me` strips `role`; `create_me` does **not**; `upload_avatar` duplicates `utilities.py` validation and never deletes previous `avatar_public_id` |
| `PollController` | [pollController.py](server/controller/pollController.py) | `poll` | `list_polls_with_results`, `get_poll_with_results`, `create_public_poll`, `update_poll`, `get_polls_by_creator_id`, `get_polls_with_results_batch` | `_apply_visibility` filters private/draft/archived from guests; `create_poll` silently drops `extension` on public polls; `get_polls_by_filter` falls back to N+1 on `PGRST202`/`42883` and raises `409` on ID mismatch; `update_poll` returns `PollResults` despite `-> PollRead` annotation |
| `PrivatePollController` | [pollController.py](server/controller/pollController.py) | `poll`, `poll_allowed_users` | `create_private_poll`, `get_poll_with_results`, `get_private_poll`, `add_poll_eligible_voters`, `delete_poll_eligible_voters` | `_prepare_invitations` casefold-dedups identifiers and generates `VT.*` codes when omitted; verifies exact returned count/identifier set (else `500`); `update_poll`, `delete_poll`, `get_my_polls` raise `NotImplementedError` (unrouted) |
| `OptionController` | [optionController.py](server/controller/optionController.py) | `poll`, `poll_options` | `add_poll_options` | **Almost entirely dead**; instantiated inside `PollController.__init__` only. `add_options` checks `len < 2` even when 1 label submitted; docstring contradicts `_EDITABLE_STATUSES = {draft, open}` |
| `VoteController` | [voteController.py](server/controller/voteController.py) | — | `cast_public_vote`, `get_poll_options_with_results`, `check_existing_vote_results`, `cast_private_vote` | `cast_vote` accepts both nested `{vote, votes}` and legacy flat receipts; `cast_private_vote` does not strip/validate `code` for whitespace-only strings |

**Supabase client factories (`core/plugins/_supabase.py`):** All four factories call `create_client()` fresh per invocation (no pooling):
- `get_supabase_admin()` — service-role key (`SB_KEY`)
- `get_supabase_auth()` — publishable key (`SB_PB`) with `SyncClientOptions(auto_refresh_token=False, persist_session=False)`
- `get_supabase_for_user(token)` — `SB_PB` + `client.postgrest.auth(token)` *(omits `SyncClientOptions`)*
- `get_supabase_guest()` — `SB_PB` *(omits `SyncClientOptions`)*

> [!IMPORTANT]
> **No SQL migrations, RLS policies, or RPC definitions are stored in this repository.** The schema above reflects only what Python code invokes.

---

## Plugins & External Services

- **Redis (`core/plugins/_redis.py`):** `upstash_redis = Redis.from_url(str(SETTINGS.REDIS_URL), socket_timeout=5, socket_connect_timeout=5)` using the standard synchronous `redis` package (`>=8.2.1`).
- **Rate Limiter (`core/security/limit.py`):** `Limiter(key_func=get_remote_address, default_limits=["60/minute"], storage_uri=str(SETTINGS.REDIS_URL), key_prefix="voterme")`.
- **Cloudinary (`core/plugins/_cloudinary.py`):** Configured at import with `secure=True`.
  - Owner prefix: `voterme_uploads/owned/{sha256(b"voterme-upload-owner-v1:" + UUID(owner_id).bytes).hexdigest()}`
  - `upload_owned_image`: `public_id = f"{prefix}/{uuid4().hex}"`, `resource_type="image"`, `type="upload"`, `overwrite=False`, `allowed_formats=["jpg", "jpeg", "png", "webp"]`; fails closed if returned `public_id` or `resource_type` diverges.
  - `delete_owned_image`: Validates ownership with `is_owned_upload` regex fullmatch (else `PermissionError` → `404`), calls `destroy(..., resource_type="image", type="upload", invalidate=True)`.
  - Unused legacy helpers: `upload_file`, `delete_file`.

---

## Schemas, Enums & Utilities

Only `ForgotPasswordRequest` and `ResetPasswordRequest` set `extra="forbid"`. All other Pydantic models default to ignoring unknown fields.

- **`schemas/polls.py`:**
  - Enums: `PollStatus` (`draft`, `open`, `closed`, `archived`), `VoterRollStatus` (`pending`, `voted`, `blocked`, `active`).
  - `PollBase`: `title` (`1..200`), `question` (`1..2000`), `category` (`1..100`), `context` (`""`, max `5000`), `tags: list[str] | None`, `thumb_url: HttpUrl | None`, `anonymous=True`, `private=False`, `opens_at`, `closes_at`, `status=open` (enforces matching tz-awareness and `closes_at > opens_at`).
  - `PollCreate`: `options` (`min_length=2`, **no `max_length`**), non-blank casefold-unique labels, optional `extension` (no count limit).
  - `PollUpdate`: rejects explicit `None` for `title`, `question`, `category`, `status`, `anonymous`; omits `private`.
  - `PollRead`, `PollResults` (adds `PollOptionResult` with `vote_count`, `percentage: Decimal 0..100`, `option_rank`, `total_votes`), `PollCreateResponse` (`generated_codes: dict[str, str]`), `PrivateBallotOptionRead`, `PrivateBallotRead` (`private: Literal[True]`, no creator/results), `PrivatePollAccess`, `PrivatePollAccessResponse`, `CreatePrivatePollExtension` (strips `identifier`, no `max_length`), `PrivatePollExtension`.
- **`schemas/user_profile.py`:** `UserRole` (`publisher`, `voter`), `dedupe_roles()`, `UserProfileBase` (`username` `3..50` normalized, `full_name` `1..200` stripped, `avatar_url: HttpUrl | None`, `role` default `[publisher, voter]` min 1), `UserProfileUpdate` (allows `avatar_url`, `avatar_public_id`, `role`), `UserProfileCreate`, `UserProfileRead`.
- **`schemas/votes.py`:** `VoteCreate(option_id: UUID, idfx?, code?)` (if either `idfx`/`code` is set, both required; no `max_length` or whitespace check on `code`), `VoteRead(id > 0 [alias id/vote_id], created_at)`, `VoteCastResponse(message, vote, votes?)`.
- **`schemas/payload/auth.py`:** `SignupRequest` (`password` `8..128`), `SignupConfirmationResponse`, `LoginRequest` (`password: str` — no bounds), `UserOut`, `SessionResponse`, `AuthVisitResponse`, `UsernameAvailabilityResponse`, `TokenResponse` (internal).
- **`schemas/payload/password_reset.py`:** `ForgotPasswordRequest`, `ResetPasswordRequest` (`code: SecretStr` — **`validate_code` is a no-op**; `password: SecretStr` `8..72` chars & `≤72` UTF-8 bytes), `RecoveryRequestedResponse`.
- **`schemas/payload/uploads.py`:** `UploadImageData`, `UploadImageResponse`, `DeleteImageData(result: Literal["ok"])`, `DeleteImageResponse`.
- **`schemas/payload/error.py`:** `ValidationIssue`, `ErrorMessage`.
- **`utils/constants.py`:** `_PUBLIC_STATUSES = ["open", "closed"]`, `_ALLOWED_ORDER_COLUMNS`, `VOTE_ERRORS` (missing `55P03`), `MAX_IMAGE_BYTES = 5 * 1024 * 1024`, `ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}`, unused `_ALLOWED_TRANSITIONS`.
- **`utils/crypter.py`:** `hash_anonymous_token(token: UUID)` → HMAC-SHA256 hex digest using `ANT_XTOKEN_PEPPER`.
- **`utils/helpers.py`:** `normalize_username` (`^[a-z0-9_.-]{3,50}$`), `strip_full_name`, `detect_image_type` (JPEG `\xff\xd8\xff`, PNG `\x89PNG\r\n\x1a\n`, WEBP `RIFF....WEBP`), `generate_invite_code()` → `"VT."` + 6–9 chars *(biased alphabet bug below)*.

---

## Verified Bugs, Security Issues & Validation Gaps

### Security & Auth
1. **Stale Redis sessions after password reset** (`controller/authController.py:222`): `reset_password` calls Supabase `auth.sign_out()` without purging `voterme:session:*`.
2. **Incomplete `delete_cookie` flags** (`core/security/sessions.py:187-190`, `core/handler/_http.py:42-43`): omit `secure`, `httponly`, `samesite`; lock failure during logout returns `503` without clearing cookie.
3. **Cookie-only anonymous Sybil protection** (`core/middleware/anonymous.py`): clearing `ant_xtk` issues a fresh UUID.
4. **Legacy SHA-1 fallback signer** (`core/middleware/anonymous.py:19-21`): still accepted when verifying `ant_xtk`.
5. **Biased & low-floor invite code entropy** (`utils/helpers.py:21-29`): `string.ascii_letters.upper() + string.digits` duplicates `A–Z` twice (52 letters + 10 digits → letters 2× more likely than digits); 25% of codes have length 6 (~31 bits uniform / ~30.69 bits Shannon).
6. **`create_me` does not strip `role`** (`controller/userProfileController.py:72`).
7. **`PATCH /users/me` accepts arbitrary `avatar_url`/`avatar_public_id`** (`schemas/user_profile.py:55-56`) with no ownership check.
8. **Rate-limit gaps & proxy-IP risk** (`core/security/limit.py:7-12`): only `/access` overrides `60/minute`; keyed by `request.client.host` (no proxy-header config); Redis outage causes unhandled `500`s.
9. **Missing `Cache-Control: no-store`** on `/users/me` (`GET`/`PATCH`), `/polls/me`, `/polls/{poll_id}/check`, and `202` signup response.
10. **Hardcoded CORS origins & missing `expose_headers`** (`server/main.py:42-51`).
11. **No-op `validate_code`** on `ResetPasswordRequest` (`schemas/payload/password_reset.py:15-19`).
12. **`is_username_available` uses anon client** (`controller/authController.py:278-288`): falsely reports available if RLS hides rows.
13. **SameSite dev inconsistency**: `ant_xtk` is `Strict` when `PRODUCTION=0`, `voterme_session` is always `Lax`.
14. **Same secret `ANT_XTOKEN_PEPPER`** reused for cookie signing and HMAC token hashing.

### Functional Bugs & Defects
15. **Password length mismatch**: signup allows `128`, reset caps at `72` chars / `72` UTF-8 bytes.
16. **`AuthController.signup` collapses all `AuthApiError` to `409`** (`controller/authController.py:121-125`).
17. **`AuthController.refresh` raises `404` instead of `401`** (`controller/authController.py:232`, unused).
18. **`VOTE_ERRORS` missing `55P03` lock timeout** (`utils/constants.py:28-35` vs `core/handler/rpc.py:49`).
19. **Return-type mismatches**: `PollController.create_poll` returns `PollResults` for `PollCreateResponse`; `update_poll` returns `PollResults` despite `-> PollRead` annotation.
20. **Orphaned Cloudinary avatars** when updating profile photo (`controller/userProfileController.py:81-116`).
21. **Hardcoded default poll ID `40`** (`server/api/routes/polls.py:40`).
22. **`PrivatePollController.{update_poll,delete_poll,get_my_polls}`** raise `NotImplementedError`.
23. **`VoteCreate.code` not stripped or blank-checked** (`schemas/votes.py:14-19`).
24. **Missing `WWW-Authenticate`** on controller-raised `401`s (`PrivatePollController._require_auth`, `UserProfileController._require_user`, `PollController`).
25. **Duplicated image validation** between `api/routes/utilities.py` and `userProfileController.py`.
26. **Sync Redis/Supabase clients** block worker threads during `5s` refresh locks; fresh `create_client()` per call.

### Validation Gaps
- No `Path(gt=0)` on `poll_id` parameters.
- No `max_length` on `PollCreate.options`, `PollCreate.extension`, `PollBase.tags`/tag items, `CreatePrivatePollExtension.identifier`/`code`, `PrivatePollAccess.identifier`/`code`, `VoteCreate.idfx`/`code`, `LoginRequest.password`, `DELETE /registrar` list/items.
- `POST /polls/private/{poll_id}/register` lacks route-level `min_length=1`; `DELETE /registrar` accepts `["   "]`.
- `PollCreate.extension` silently ignored on public polls.
- `REFRESH_MAX_AGE` / `COMMON_MAX_AGE` accept negative integers.

---

## Dead / Unused Code

- **Entrypoints & deps:** `backend/main.py`, `python-dateutil` in `pyproject.toml`.
- **WebSockets:** `server/api/websockets/analytics.py` (`AnalyticsRouter`), `server/api/websockets/feeds.py`.
- **Core:** `core/dependencies/jwks.py` (`decode_supabase_jwt`), `get_bearer_token` & `get_user_client` (`dependencies/auth.py`), `_set_refresh_cookie` & unused `Request` (`handler/_http.py`), `handle_vote_error` (`handler/exceptions.py`), `upload_file` & `delete_file` (`plugins/_cloudinary.py`).
- **Controllers:** `AuthController.refresh` (+ unused `ClientOptions`), `OptionController` (entirely dead except `_fetch_options` for unused `_build_poll_reads`), `PollController.{_allowed_poll_ids,_build_poll_read,_build_poll_reads,_get_owned_poll,_validate_schedule,__votes_ctrl,__option_ctrl}` (+ unused `Any`, `_ALLOWED_TRANSITIONS`).
- **Schemas, routes & constants:** `PollOptionsResult`, `PollStatusUpdate`, `AccountBase`/`SupabaseAcct`, `SecureVoteRegister`, `payload/context.py` (`CONTROLLER`), unused `model_validator`/`HttpUrl`/`HTTPException`, `_ALLOWED_TRANSITIONS`.
- **Debug prints:** Only lifespan startup/shutdown lines in `server/main.py:17,22`.

---

## Historical Checklist

Preserved from original `README.md` (`02-11-2026`):
- `[]` create poll
- `[]` create user
- `[]` complete user workflow (login, signup, auth, jwt)
