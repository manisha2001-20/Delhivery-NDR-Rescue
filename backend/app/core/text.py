"""Control characters in free text. PostgreSQL refuses NUL in text columns (the request would end in a
500), half a surrogate pair ("\\ud800" in JSON) cannot be encoded at all, and other control characters have no place in a chat message, a brand greeting or an address."""
from __future__ import annotations

import unicodedata
from typing import Annotated

from pydantic import AfterValidator

_KEEP = {"\n", "\t"}


def has_control_chars(s: str) -> bool:
    return any(unicodedata.category(c) in ("Cc", "Cs") and c not in _KEEP for c in s)


def clean_text(s: str) -> str:
    """For customer text, which must never fail: drop control characters, keep newlines and tabs."""
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in s if c in _KEEP or unicodedata.category(c) not in ("Cc", "Cs"))


def _refuse(s: str) -> str:
    if has_control_chars(s):
        raise ValueError("text contains control characters")
    return s


PlainText = Annotated[str, AfterValidator(_refuse)]  # for desk and settings input: refused with a 422
