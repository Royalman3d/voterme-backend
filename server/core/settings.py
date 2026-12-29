from os import getenv
from dotenv import load_dotenv

load_dotenv()


def required(key: str) -> str:
    value = getenv(key)

    if not value or not value.strip():
        raise RuntimeError(f"Missing environment variable: {key}")

    return value


class SETTINGS:
    # Supabase
    SB_URL = required("SUPABASE_URL")
    SB_KEY = required("SUPABASE_KEY")
    SB_PB = required("SUPABASE_PB_KEY")

    # Authentication
    REF_NAME = required("REF_NAME")
    SES_NAME = required("SES_NAME")
    ANONYMOUS_TK_NAME = required("ANONYMOUS_TK_NAME")

    REFRESH_MAX_AGE = int(getenv("REFRESH_MAX_AGE") or "43200")
    COMMON_MAX_AGE = int(getenv("COMMON_MAX_AGE") or "43200")

    ANT_XTOKEN_PEPPER = required("ANT_XTOKEN_PEPPER")
    ANT_XSALT = required("ANT_XSALT")

    # Redis
    REDIS_URL = required("REDIS_URL")

    # Cloudinary
    CLOUDINARY_CLOUD_NAME = required("CLOUDINARY_CLOUD_NAME")
    CLOUDINARY_API_KEY = required("CLOUDINARY_API_KEY")
    CLOUDINARY_API_SECRET = required("CLOUDINARY_API_SECRET")

    # Application
    FRONTEND = getenv("FRONTEND_URL", "http://localhost:3000")

    IN_PROD = getenv("PRODUCTION", "0").strip().lower() in (
        "1", "true", "yes"
    )