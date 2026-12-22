"""Voice provider callbacks (Twilio). Every request must carry a valid X-Twilio-Signature."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models.entities import VoiceCall
from app.services import voice

router = APIRouter(prefix="/api/voice", tags=["voice"])


async def _verified_call(request: Request, db: Session) -> tuple[VoiceCall, dict]:
    if get_settings().voice_provider != "twilio":
        raise HTTPException(404, "no voice provider configured")
    from urllib.parse import parse_qsl  # Twilio posts application/x-www-form-urlencoded
    form = dict(parse_qsl((await request.body()).decode("utf-8", "replace"), keep_blank_values=True))
    url = get_settings().public_base_url.rstrip("/") + request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if not voice.twilio_signature_ok(url, form, request.headers.get("X-Twilio-Signature")):
        raise HTTPException(401, "bad signature")
    try:
        call = db.get(VoiceCall, int(request.query_params.get("call", "0")))
    except ValueError:
        call = None
    if call is None or (call.external_id and form.get("CallSid") not in (None, call.external_id)):
        raise HTTPException(404, "unknown call")
    return call, form


@router.post("/status")
async def status(request: Request, db: Session = Depends(get_db)):
    call, form = await _verified_call(request, db)
    voice.apply_status(db, call, str(form.get("CallStatus", "")))
    return {"ok": True, "status": call.status}


@router.post("/gather")
async def gather(request: Request, db: Session = Depends(get_db)):
    call, form = await _verified_call(request, db)
    digits = str(form.get("Digits", ""))
    if digits:
        voice.record_keypress(db, call, digits)
    reply = {"en": "Thank you. Our team will contact you shortly.",
             "hinglish": "Dhanyavaad. Hamari team aapse jald sampark karegi.",
             "hi": "धन्यवाद। हमारी टीम जल्द ही आपसे संपर्क करेगी।",
             "ta": "நன்றி. எங்கள் குழு விரைவில் உங்களைத் தொடர்பு கொள்ளும்."}.get(call.language)
    lang, v = voice.SAY.get(call.language, voice.SAY["en"])
    from xml.sax.saxutils import escape
    xml = f'<Response><Say language="{lang}" voice="{v}">{escape(reply or "Thank you.")}</Say></Response>'
    return Response(xml, media_type="application/xml")
