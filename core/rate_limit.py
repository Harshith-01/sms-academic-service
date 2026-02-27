from slowapi import Limiter
from slowapi.util import get_remote_address
from fastapi import Request


def safe_rate_limit_key(request: Request):
    """
    Production-safe key function.
    Never crashes.
    Falls back to IP safely.
    """

    try:
        user = getattr(request.state, "user", None)

        if isinstance(user, dict):
            user_id = user.get("sub") or user.get("user_id")
            if user_id:
                return f"user:{user_id}"

    except Exception:
        pass

    # Always fallback safely
    return f"ip:{get_remote_address(request)}"


limiter = Limiter(
    key_func=safe_rate_limit_key,
    default_limits=["100/minute"]  # Global limit
)