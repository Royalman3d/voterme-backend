from schemas.polls import PollStatus

PUBLIC_STATUSES = ["open", "closed"]

ALLOWED_ORDER_COLUMNS = {
    "created_at",
    "opens_at",
    "closes_at",
    "title",
}

VOTE_ERRORS = {
    "23505": (409, "VOTE_ALREADY_RECORDED"),
    "P0002": (404, "POLL_NOT_FOUND"),
    "42501": (403, "POLL_NOT_ACCESSIBLE"),
    "55000": (409, "POLL_NOT_OPEN"),
    "22023": (422, "INVALID_VOTE_REQUEST"),
    "57014": (503, "VOTE_SERVICE_UNAVAILABLE"),
    "55P03": (503, "VOTE_SERVICE_UNAVAILABLE"),
}

MAX_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}