
import secrets
import string
import re

_USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,50}$")

def normalize_username(v: str) -> str:
    v = v.strip().lower()
    if not _USERNAME_RE.fullmatch(v):
        raise ValueError(
            "username must be 3-50 chars using a-z, 0-9, '_', '-', '.'"
        )
    return v


def strip_full_name(v: str) -> str:
    return " ".join(v.split())


def generate_invite_code() -> str:
    alphabet = string.ascii_uppercase + string.digits
    length = secrets.randbelow(3) + 10  # 10–12 uniform characters (~51.7–62.0 bits)

    code = ''.join(
        secrets.choice(alphabet)
        for _ in range(length)
    )
    return f"VT.{code}"

def detect_image_type(contents: bytes) -> str | None:
    """Cheap signature check; Cloudinary performs actual image decoding."""
    if contents.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    if contents.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"

    if (
        len(contents) >= 12
        and contents[:4] == b"RIFF"
        and contents[8:12] == b"WEBP"
    ):
        return "image/webp"

    return None
