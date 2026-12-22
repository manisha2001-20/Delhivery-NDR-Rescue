"""Bonus: outbound voice call for customers who stay silent after the one reminder.

Off by default (VOICE_PROVIDER=none). No telephony vendor is connected in this pilot, so the only
other provider is "simulated": it records a VOICE_CALL_QUEUED timeline event with the call script in
the customer's language and never claims a call was placed. A real vendor (Exotel, Twilio, ...)
plugs in by implementing VoiceProvider.place_call. Failures here never affect the conversation.
"""
from __future__ import annotations

import logging
from typing import Protocol

from app.core.config import get_settings
from app.core.pii import mask_phone

log = logging.getLogger(__name__)

SCRIPTS = {
    "en": "Hello, this is {brand} delivery support. We could not deliver your {item}. Press 1 to get it delivered "
          "tomorrow, press 2 to talk to our team.",
    "hinglish": "Namaste, {brand} delivery support se call hai. Aapka {item} deliver nahi ho paya. Kal delivery ke "
                "liye 1 dabayein, team se baat karne ke liye 2.",
    "hi": "नमस्ते, {brand} डिलीवरी सपोर्ट से कॉल है। आपका {item} डिलीवर नहीं हो पाया। कल डिलीवरी के लिए 1 दबाएँ, "
          "टीम से बात करने के लिए 2।",
    "ta": "வணக்கம், இது {brand} டெலிவரி உதவி. உங்கள் {item} டெலிவரி செய்ய முடியவில்லை. நாளை டெலிவரிக்கு 1 அழுத்தவும், "
          "எங்கள் குழுவுடன் பேச 2 அழுத்தவும்.",
}


class VoiceProvider(Protocol):
    name: str

    async def place_call(self, phone: str, script: str, language: str) -> dict: ...


class SimulatedVoice:
    name = "simulated"

    async def place_call(self, phone: str, script: str, language: str) -> dict:
        return {"status": "queued_simulated", "note": "no telephony provider connected; call not placed"}


def get_voice_provider() -> VoiceProvider | None:
    return SimulatedVoice() if get_settings().voice_provider == "simulated" else None


def call_script(language: str, brand: str, item: str) -> str:
    return SCRIPTS.get(language, SCRIPTS["en"]).format(brand=brand, item=item or "order")


async def request_call(phone: str | None, language: str, brand: str, item: str) -> dict | None:
    provider = get_voice_provider()
    if provider is None or not phone:
        return None
    script = call_script(language, brand, item)
    try:
        res = await provider.place_call(phone, script, language)
    except Exception as exc:  # optional service: never break the core flow
        log.warning("voice provider failed: %s", type(exc).__name__)
        return {"status": "failed", "provider": provider.name}
    return {**res, "provider": provider.name, "to": mask_phone(phone), "script": script, "language": language}
