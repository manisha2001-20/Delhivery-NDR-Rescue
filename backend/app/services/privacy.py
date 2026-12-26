"""What the read-only console may show of a chat. The address on file is masked, and so is a new one the customer types."""
from __future__ import annotations

from collections.abc import Iterable

from app.agents.nlu_rules import address_segments, classify, split_wish
from app.core.pii import redact_text
from app.models.entities import Conversation, Message, Shipment


def _split(*values) -> set[str]:
    return {p.strip(" .।") for v in values if v for p in str(v).split(",") if len(p.strip(" .।")) > 2}


def _fields(a: dict | None) -> set[str]:
    return _split((a or {}).get("line1"), (a or {}).get("landmark"))


def typed_address(text: str) -> set[str]:
    """The street and landmark in a message, if it holds an address."""
    a = classify(text).address
    found = _split(a.line1, a.landmark)
    # "my old address is Flat 5, Palm Grove, the new one is ...": only the new one is parsed, both are hidden
    return found | address_segments(text) if found and split_wish(text)[0] != text else found


def address_parts(shipment: Shipment | None, conversations: Iterable[Conversation] = (), messages: Iterable[Message] = ()) -> list[str]:
    parts = _fields(shipment.address if shipment else None)
    for c in conversations:
        ctx = c.context or {}
        parts |= _fields(ctx.get("addr")) | _fields(ctx.get("pending"))
    for m in messages:
        if m.direction == "inbound":
            parts |= _fields((m.nlu or {}).get("address")) | typed_address(m.text)
    return sorted(parts)


def masked(text: str, names: list[str], parts: Iterable[str]) -> str:
    return redact_text(text, names, list(parts))
