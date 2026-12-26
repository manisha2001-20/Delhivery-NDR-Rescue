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
UPI_RE = re.compile(r"[^\s@\uff20,;:()\[\]<>\"'/=]{1,64}(?: ?[@\uff20] ?|\s?[(\[]\s?at\s?[)\]]\s?)[A-Za-z][\w-]+(?:\.\w+)*", re.I)  # ravi.kumar@okaxis: a payment address, no dot after the @
URL_RE = re.compile(r"https?://\S+")  # a pay link opens the customer's order
# Seven digits or more, however they are spaced and in any script (\d matches ९ and ௯ too): phone, card, Aadhaar, account
# number. A date such as 2026-12-26 is not one.
LONG_NUMBER_RE = re.compile(r"(?<!\d)(?!\d{4}-\d\d-\d\d(?!\d))\d(?:[\s.,()/*_\u00b7\u2022\u2010-\u2015\u200b-\u200d\u2060-]{0,2}\d){6,}")
PAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}\d{4}[A-Za-z](?![A-Za-z0-9])")  # Indian tax number
CODE_RE = re.compile(r"\b(otp|cvv|cvc|upi pin|mpin|atm pin)\b(\W{0,3}(?:is|hai|no|number|code)?\W{0,3})\d{3,8}(?!\d)", re.I)
# a phone number or Aadhaar said in words: seven digit words or more in a row
_DIGIT_WORDS = ("zero|one|two|three|four|five|six|seven|eight|nine|double|triple|shunya|ek|do|teen|char|chaar|paanch|panch|che|chhe|chah|chhah|saat|"
                "aath|nau|शून्य|एक|दो|तीन|चार|पांच|पाँच|छह|छः|छे|सात|आठ|नौ|பூஜ்ஜியம்|பூஜ்யம்|ஒன்று|ஒன்னு|இரண்டு|ரெண்டு|மூன்று|மூணு|நான்கு|நாலு|"
                "ஐந்து|அஞ்சு|ஆறு|ஏழு|எட்டு|ஒன்பது")
SPOKEN_RE = re.compile(rf"(?<!\w)(?:(?:{_DIGIT_WORDS})[\s,.-]{{1,3}}){{6,}}(?:{_DIGIT_WORDS})(?!\w)", re.I)
PIN_RE = re.compile(r"(?<!\d)\d{4,}|(?<![\d.])(?!0)\d{3}[ -]\d{3}(?!\d)")  # and a pincode written "560 038"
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


def mask_pincode(pin: str | None) -> str:
    return str(pin)[:3] + "***" if pin else ""


def mask_address(a: dict | None) -> dict:
    """An address (or anything that holds one) for the open console: the city stays, the rest is only hinted at."""
    out = dict(a or {})
    for k in ("line1", "landmark"):
        if k in out:
            out[k] = mask_address_line(out[k])
    if "pincode" in out:
        out["pincode"] = mask_pincode(out["pincode"])
    return out


def mask_address_line(line: str | None) -> str:
    """Keep the shape, hide house numbers and street names."""
    if not line:
        return ""
    parts = [p.strip() for p in line.split(",") if p.strip()]
    return ", ".join(p[0] + "***" for p in parts)


def _mask_contacts(text: str) -> str:
    out = UPI_RE.sub("[UPI]", EMAIL_RE.sub("[EMAIL]", URL_RE.sub("[LINK]", text)))
    out = SPOKEN_RE.sub("[NUMBER]", CODE_RE.sub(r"\1\2[NUMBER]", PAN_RE.sub("[PAN]", out)))
    return LONG_NUMBER_RE.sub("[NUMBER]", PHONE_RE.sub("[PHONE]", out))


def mask_note(text: str | None, names: list[str] | None = None, address_parts: list[str] | None = None) -> str | None:
    """For system notes in the open console (a courier's remark, a provider's error, a TMS event): these come from outside
    and may quote a customer. Contact data, links and pincodes go; dates, codes and AWBs stay readable."""
    if not text:
        return text
    return LOG_PINCODE_RE.sub("[PINCODE]", _mask_known(_mask_contacts(str(text)), names, address_parts))


def _mask_known(out: str, names: list[str] | None, address_parts: list[str] | None) -> str:
    for part in sorted([p for p in (address_parts or []) if p and len(p) > 2], key=len, reverse=True):
        out = re.sub(re.escape(part), "[ADDRESS]", out, flags=re.IGNORECASE)
    for name in names or []:
        for token in sorted({name, *name.split()}, key=len, reverse=True):
            if len(token) > 2:
                # not \b: a Hindi or Tamil name often ends in a vowel sign, which is no word character
                out = re.sub(rf"(?<!\w){re.escape(token)}(?!\w)", "[NAME]", out, flags=re.IGNORECASE)
    return out


def redact_text(text: str, names: list[str] | None = None, address_parts: list[str] | None = None) -> str:
    """Redact free text before it leaves our system (LLM) or lands in logs."""
    if not text:
        return text
    out = _mask_contacts(text)
    return PIN_RE.sub("[NUMBER]", _mask_known(out, names, address_parts))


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
        if record.exc_info:  # an exception often quotes the value it failed on; formatters print this text as it is
            record.exc_text = _mask_log_text(record.exc_text or logging.Formatter().formatException(record.exc_info))
        if isinstance(getattr(record, "path", None), str):  # the JSON formatter writes the path separately
            record.path = EVAL_SECRET_RE.sub(r"\1.***", record.path)
        return True


LOG_PINCODE_RE = re.compile(r"(?<![\w-])[1-9]\d{5}(?![\w-])")
# the secret half of an evaluation conversation id (routes_eval.eval_id) is a credential: never logged
EVAL_SECRET_RE = re.compile(r"(/api/eval/conversations/[0-9a-f]{8,64})\.[0-9a-f]{16,64}")


LOG_NUMBER_RE = re.compile(r"(?<![\w-])(?!\d{4}-\d\d-\d\d(?!\d))\d{3,}(?:[ -]?\d{3,}){2,}(?![\w-])")  # card, Aadhaar, account number


def _mask_log_text(msg: str) -> str:
    msg = EVAL_SECRET_RE.sub(r"\1.***", msg)  # first: a hex secret can contain a phone-like digit run
    msg = PHONE_RE.sub("[PHONE]", EMAIL_RE.sub("[EMAIL]", msg))
    msg = CODE_RE.sub(r"\1\2[NUMBER]", PAN_RE.sub("[PAN]", UPI_RE.sub("[UPI]", msg)))
    msg = LOG_NUMBER_RE.sub("[NUMBER]", msg)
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
