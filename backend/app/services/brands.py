"""What a brand's settings mean for the agent. The one place that reads them, so that a setting cannot be shown and not applied.

A value that cannot be right (an old import, a hand-edited row) never stops a conversation: tone, languages and texts go back
to the default; unreadable actions mean that the AI writes nothing and the desk decides.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.agents.agent import SUPPORTED_ACTIONS
from app.agents.safety import check_outgoing
from app.agents.templates import LANGS, TONES
from app.core.text import clean_text
from app.models.entities import Brand

log = logging.getLogger("brands")


@dataclass(frozen=True)
class BrandSettings:
    name: str = "your brand"
    tone: str = "friendly"
    languages: list[str] = field(default_factory=lambda: list(LANGS))
    actions: list[str] = field(default_factory=lambda: sorted(SUPPORTED_ACTIONS))
    greeting: str = ""
    signoff: str = ""


def _known(value, allowed) -> list[str] | None:
    return [x for x in dict.fromkeys(v for v in value if isinstance(v, str)) if x in allowed] if isinstance(value, list) else None


def _text(brand: Brand, name: str) -> str:
    text = clean_text(getattr(brand, name) or "").strip()[:200]
    if check_outgoing(text):  # the API refuses it; the whole message would be blocked with it
        log.error("brand %s: %s ignored, it promises something nobody may promise", brand.id, name)
        return ""
    return text


def settings_of(brand: Brand | None) -> BrandSettings:
    if brand is None:
        return BrandSettings()
    languages, actions = _known(brand.supported_languages, LANGS), _known(brand.allowed_actions, SUPPORTED_ACTIONS)
    if not languages or actions is None or brand.tone not in TONES:
        log.warning("brand %s: unusable settings replaced by safe ones", brand.id)
    return BrandSettings(name=brand.name, tone=brand.tone if brand.tone in TONES else "friendly", languages=languages or list(LANGS),
                         actions=actions or [], greeting=_text(brand, "greeting"), signoff=_text(brand, "signoff"))
