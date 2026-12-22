from __future__ import annotations

import hmac

from fastapi import Header, HTTPException

from app.core.config import get_settings


def has_ops_token(x_ops_token: str | None = Header(default=None)) -> bool:
    """Read endpoints are open but PII-masked; a valid ops token reveals raw customer text."""
    return bool(x_ops_token) and hmac.compare_digest(x_ops_token, get_settings().ops_token)


def http_error(status: int, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail=message)
