from __future__ import annotations

from fastapi import HTTPException


def http_error(status: int, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail=message)
