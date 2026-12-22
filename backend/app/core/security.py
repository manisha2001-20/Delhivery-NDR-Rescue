"""Server-side authorization and secret handling."""
from __future__ import annotations

import base64
import hashlib
import hmac

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Header, HTTPException, status

from app.core.config import get_settings


def _fernet() -> Fernet:
    key = hashlib.sha256(get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:  # secret_key rotated
        raise RuntimeError("Stored credential cannot be decrypted; SECRET_KEY changed?") from exc


def key_fingerprint(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()[:16]


def require_ops_token(x_ops_token: str | None = Header(default=None)) -> str:
    """Every mutating console endpoint (takeover, operator messages, manual actions,
    brand edits, sync) needs the ops token. Read-only views are PII-masked instead."""
    expected = get_settings().ops_token
    if not x_ops_token or not hmac.compare_digest(x_ops_token, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Ops token required")
    return x_ops_token
