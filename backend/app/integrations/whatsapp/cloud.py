"""WhatsApp Business Cloud API (Meta Graph API).

- Webhook verification: GET with hub.mode=subscribe and hub.verify_token -> echo hub.challenge.
- Webhook authenticity: every POST carries X-Hub-Signature-256 = HMAC-SHA256(app secret, raw body).
- Sending: POST /{phone_number_id}/messages. A business-initiated first message must be an approved
  template; free text is allowed only within 24 h of the customer's last message.

Nothing here runs unless WHATSAPP_* settings are present. No live number is connected in this
repository, so this path is tested against a mocked Graph API only.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
from dataclasses import dataclass, field

import httpx

from app.core.config import get_settings
from app.core.pii import mask_phone
from app.core.security import same_secret

log = logging.getLogger("whatsapp")

GRAPH = "https://graph.facebook.com"
TEMPLATE_LANG = {"en": "en", "hi": "hi", "hinglish": "en", "ta": "ta"}

_transport: httpx.AsyncBaseTransport | None = None  # tests inject a mock Graph API


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    global _transport
    _transport = transport


def verify_signature(raw_body: bytes, header: str | None, app_secret: str) -> bool:
    if not header or not header.startswith("sha256=") or not app_secret:
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return same_secret(header[len("sha256="):], expected)


@dataclass
class Inbound:
    wamid: str
    phone: str
    text: str
    kind: str
    timestamp: str = ""


@dataclass
class StatusUpdate:
    wamid: str
    status: str  # sent | delivered | read | failed
    error: str = ""


@dataclass
class WebhookBatch:
    messages: list[Inbound] = field(default_factory=list)
    statuses: list[StatusUpdate] = field(default_factory=list)


def parse_webhook(payload: dict) -> WebhookBatch:
    """Tolerant parser: unknown shapes are skipped, never raised."""
    out = WebhookBatch()
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return out
    for entry in payload.get("entry") or []:
        for change in (entry or {}).get("changes") or []:
            value = (change or {}).get("value") or {}
            for m in value.get("messages") or []:
                kind = m.get("type", "")
                if kind == "text":
                    text = (m.get("text") or {}).get("body", "")
                elif kind == "button":
                    text = (m.get("button") or {}).get("text", "")
                elif kind == "interactive":
                    i = m.get("interactive") or {}
                    text = ((i.get("button_reply") or i.get("list_reply") or {}).get("title", ""))
                else:  # image, audio, location...: the agent asks for text
                    text = ""
                if m.get("id") and m.get("from"):
                    out.messages.append(Inbound(m["id"], m["from"], text, kind, m.get("timestamp", "")))
            for st in value.get("statuses") or []:
                if st.get("id") and st.get("status"):
                    err = "; ".join(f"{e.get('code')}: {e.get('title')}" for e in st.get("errors") or [])
                    out.statuses.append(StatusUpdate(st["id"], st["status"], err[:300]))
    return out


class WhatsAppError(Exception):
    def __init__(self, status: int, message: str, retryable: bool):
        super().__init__(message)
        self.status, self.message, self.retryable = status, message, retryable


class WhatsAppClient:
    def __init__(self) -> None:
        s = get_settings()
        self.url = f"{GRAPH}/{s.whatsapp_api_version}/{s.whatsapp_phone_number_id}/messages"
        self.headers = {"Authorization": f"Bearer {s.whatsapp_access_token}"}

    async def _post(self, body: dict) -> str:
        async with httpx.AsyncClient(transport=_transport, timeout=10.0) as http:
            for attempt in range(2):
                try:
                    r = await http.post(self.url, json=body, headers=self.headers)
                except httpx.TransportError as exc:
                    if attempt == 0:
                        await asyncio.sleep(0.5)
                        continue
                    raise WhatsAppError(0, type(exc).__name__, retryable=True) from exc
                if r.status_code == 200:
                    return r.json()["messages"][0]["id"]
                retryable = r.status_code == 429 or r.status_code >= 500
                if retryable and attempt == 0:
                    await asyncio.sleep(0.5)
                    continue
                try:
                    msg = r.json().get("error", {}).get("message", "")
                except ValueError:
                    msg = r.text
                raise WhatsAppError(r.status_code, msg[:200], retryable)
        raise WhatsAppError(0, "unreachable", retryable=True)

    async def send_text(self, to: str, body: str) -> str:
        log.info("whatsapp text -> %s", mask_phone(to))
        return await self._post({"messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
                                 "type": "text", "text": {"preview_url": False, "body": body[:4096]}})

    async def send_template(self, to: str, name: str, language: str, params: list[str] | None = None,
                            language_code: str = "") -> str:
        log.info("whatsapp template %s -> %s", name, mask_phone(to))
        template: dict = {"name": name, "language": {"code": language_code or TEMPLATE_LANG.get(language, "en")}}
        if params:
            template["components"] = [{"type": "body", "parameters": [{"type": "text", "text": p[:60]} for p in params]}]
        return await self._post({"messaging_product": "whatsapp", "to": to, "type": "template", "template": template})
