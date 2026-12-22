"""Phone numbers in one canonical form, so '9876543210', '+91 98765 43210' and WhatsApp's
'919876543210' are the same customer (and the same opt-out)."""
import re


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return digits


def to_e164_india(phone: str) -> str:
    d = normalize_phone(phone)
    return "+91" + d if len(d) == 10 else "+" + d
