from dataclasses import dataclass
from fastapi import Header, HTTPException, status
from .config import get_settings


@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    display_name: str
    is_authenticated: bool


def get_current_user(
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None),
) -> CurrentUser:
    """
    Pluggable authentication dependency.

    In self-hosted mode (`TONESCRIPT_AUTH_MODE=none`), requests resolve to the
    default local workspace user so every DB record and storage path is still
    cleanly tenant-scoped for seamless migration to hosted multi-user auth.
    """
    settings = get_settings()

    if settings.auth_mode == "none":
        uid = (x_user_id or settings.default_user_id).strip() or settings.default_user_id
        # Keep local header safe against path traversal
        safe_uid = "".join(ch for ch in uid if ch.isalnum() or ch in ("-", "_")) or settings.default_user_id
        return CurrentUser(user_id=safe_uid, display_name="Local Studio", is_authenticated=True)

    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"Auth mode '{settings.auth_mode}' is reserved for hosted deployment.",
    )
