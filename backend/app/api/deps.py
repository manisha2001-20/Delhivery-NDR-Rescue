from __future__ import annotations

from fastapi import Header, HTTPException, Request

from app.core.security import check_ops_token, client_id


def has_ops_token(request: Request, x_ops_token: str | None = Header(default=None)) -> bool:
    """Read endpoints are open but PII-masked; a valid ops token reveals raw customer text.
    Wrong tokens count towards the same brute-force lockout as the write endpoints."""
    return check_ops_token(x_ops_token, client_id(request))


def http_error(status: int, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail=message)
