"""PII masking for logs, LLM prompts and the console.

Two kinds of masking:
- display masking (keep a hint so operators can recognise a record): "Asha Verma" -> "A*** V****"
- redaction for third parties (LLM prompts, logs): phone numbers, pincodes, house numbers,
  known names and address text are replaced by placeholder tokens.
"""
from __future__ import annotations

import hashlib
import logging
import re

PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PIN_RE = re.compile(r"(?<!\d)\d{4,7}(?!\d)")
DIGITS_RE = re.compile(r"\d+")


def hash_value(value: str, salt: str = "") -> str:
    return hashlib.sha256((salt + (value or "")).encode("utf-8")).hexdigest()


def mask_name(name: str | None) -> str:
    if not name:
        return ""
    return " ".join(p[0] + "*" * (len(p) - 1) if len(p) > 1 else p for p in name.split())


def mask_phone(phone: str | None) -> str:
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    return "*" * max(len(digits) - 4, 0) + digits[-4:]


def mask_address_line(line: str | None) -> str:
    """Keep the shape, hide house numbers and street names."""
    if not line:
        return ""
    parts = [p.strip() for p in line.split(",") if p.strip()]
    return ", ".join(p[0] + "***" for p in parts)


def redact_text(text: str, names: list[str] | None = None, address_parts: list[str] | None = None) -> str:
    """Redact free text before it leaves our system (LLM) or lands in logs."""
    if not text:
        return text
    out = EMAIL_RE.sub("[EMAIL]", text)
    out = PHONE_RE.sub("[PHONE]", out)
    for part in sorted([p for p in (address_parts or []) if p and len(p) > 2], key=len, reverse=True):
        out = re.sub(re.escape(part), "[ADDRESS]", out, flags=re.IGNORECASE)
    for name in names or []:
        for token in sorted({name, *name.split()}, key=len, reverse=True):
            if len(token) > 2:
                out = re.sub(rf"\b{re.escape(token)}\b", "[NAME]", out, flags=re.IGNORECASE)
    out = PIN_RE.sub("[NUMBER]", out)
    return out


def redact_for_llm(text: str, names: list[str] | None = None, address_parts: list[str] | None = None) -> str:
    """Stricter than log redaction: any comma-separated address segment containing a
    digit, and every number, is removed. The LLM only needs the structure of the
    message (is it an address? a date? a refusal?), never the content."""
    out = redact_text(text, names, address_parts)
    # Anything address-shaped (a comma list with a number in it, or an address cue) is cut
    # from its first numbered segment onwards: street, landmark and pincode all go.
    segments = out.split(",")
    first = next((i for i, seg in enumerate(segments) if re.search(r"\d|\[NUMBER\]", seg)), None)
    cue = re.search(r"\b(?:near|landmark|address|flat|house|plot|sector|lane|road|street|nagar|colony|pin)\b|"
                    r"के पास|पता|அருகில்|முகவரி", out, re.I)
    if first is not None and (len(segments) > 1 or cue):
        sentences = re.split(r"(?<=[.:।!?])\s+", out)
        kept = [s for s in sentences if not re.search(r"\d|\[NUMBER\]|,", s)]
        out = (" ".join(kept) + " [ADDRESS]").strip()
    return DIGITS_RE.sub("[N]", out)


class PIIFilter(logging.Filter):
    """Scrubs phone numbers and long digit runs from every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # pragma: no cover
            return True
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
            # uvicorn's formatter unpacks these five itself, so they are masked in place, not flattened.
            # The query string is dropped, as in the app's own access log.
            client, method, path, version, status = record.args
            record.args = (client, method, _mask_log_text(str(path).split("?", 1)[0]), version, status)
            return True
        record.msg = _mask_log_text(msg)
        record.args = None
        if isinstance(getattr(record, "path", None), str):  # the JSON formatter writes the path separately
            record.path = EVAL_SECRET_RE.sub(r"\1.***", record.path)
        return True


LOG_PINCODE_RE = re.compile(r"(?<![\w-])[1-9]\d{5}(?![\w-])")
# the secret half of an evaluation conversation id (routes_eval.eval_id) is a credential: never logged
EVAL_SECRET_RE = re.compile(r"(/api/eval/conversations/[0-9a-f]{8,64})\.[0-9a-f]{16,64}")


def _mask_log_text(msg: str) -> str:
    msg = EVAL_SECRET_RE.sub(r"\1.***", msg)  # first: a hex secret can contain a phone-like digit run
    msg = PHONE_RE.sub("[PHONE]", EMAIL_RE.sub("[EMAIL]", msg))
    return LOG_PINCODE_RE.sub("[PINCODE]", msg)


def protect_logger(name: str) -> None:
    """Attach the PII filter to a library logger that has its own handlers (e.g. uvicorn)."""
    for h in logging.getLogger(name).handlers:
        if not any(isinstance(f, PIIFilter) for f in h.filters):
            h.addFilter(PIIFilter())


def configure_logging(level: int = logging.INFO, fmt: str = "text") -> None:
    """fmt="json" writes one JSON object per line (production); every handler masks PII."""
    root = logging.getLogger()
    if not any(isinstance(f, PIIFilter) for h in root.handlers for f in h.filters):
        handler = logging.StreamHandler()
        if fmt == "json":
            from app.core.observability import JsonFormatter
            handler.setFormatter(JsonFormatter())
        else:
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        handler.addFilter(PIIFilter())
        root.handlers = [handler]
    root.setLevel(level)
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
