import secrets

from fastapi import Header, HTTPException

from .config import get_settings


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Server-to-server authentication. The backend sends X-API-Key; browsers never should."""
    settings = get_settings()
    if not settings.api_key:
        if settings.env == "production":
            raise HTTPException(status_code=500, detail="Service misconfigured")
        return  # development convenience only
    if not x_api_key or not secrets.compare_digest(x_api_key, settings.api_key):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
