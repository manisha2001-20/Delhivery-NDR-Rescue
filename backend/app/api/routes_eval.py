"""Automated-evaluation endpoints. Paths and shapes are fixed by the challenge."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.text import PlainText
from app.database.session import get_db
from app.integrations.tms.client import TmsAuthError, TmsError, TmsUnavailable
from app.models.entities import Conversation
from app.services import conversations as convs
from app.services.ingest import InvalidNdr
from app.services.tenants import get_or_create_tenant, make_client, tenant_api_key

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


class StartRequest(BaseModel):
    awb: PlainText = Field(min_length=1, max_length=40)
    tms_api_key: str = Field(min_length=1, max_length=200)


class MessageIn(BaseModel):
    text: str = Field(default="", max_length=4000)


class MessagesRequest(BaseModel):
    messages: list[MessageIn] = Field(default_factory=list, max_length=20)


class MessageOut(BaseModel):
    text: str


class ConversationResponse(BaseModel):
    conversation_id: str
    messages: list[MessageOut]
    state: str | None = None
    outcome: str | None = None
    decisions: list[dict] = Field(default_factory=list)  # one structured decision per customer message handled


def eval_id(db: Session, conv: Conversation) -> str:
    """The id the evaluation API hands out: the conversation id plus a random secret kept with the
    conversation (`context["eval_secret"]`, never returned by any other endpoint). The plain id is shown in
    the read-only console and this contract has no key on the messages call, so the id is the credential:
    only someone who received it from POST /conversations (which needs the TMS key) can post."""
    import secrets
    ctx = dict(conv.context or {})
    if not ctx.get("eval_secret"):
        ctx["eval_secret"] = secrets.token_hex(16)
        conv.context = ctx
        db.commit()
    return f"{conv.id}.{ctx['eval_secret']}"


def _eval_conversation(db: Session, value: str) -> Conversation | None:
    import hmac
    conv_id, _, secret = value.partition(".")
    conv = db.get(Conversation, conv_id) if conv_id and secret else None
    stored = str((conv.context or {}).get("eval_secret") or "") if conv is not None else ""
    if conv is None or conv.source != "eval" or not stored or not hmac.compare_digest(stored.encode(), secret.encode()):
        return None
    return conv


def _tms_http_error(exc: TmsError) -> HTTPException:
    if isinstance(exc, TmsAuthError):
        return HTTPException(401, "TMS rejected the API key")
    if isinstance(exc, TmsUnavailable):
        return HTTPException(503, f"TMS unavailable after retries: {exc.code}")
    return HTTPException(502, f"TMS error: {exc.code}")


@router.post("/conversations", response_model=ConversationResponse)
async def start(req: StartRequest, db: Session = Depends(get_db)):
    from sqlalchemy import select

    from app.models.entities import Shipment, Tenant
    from app.core.security import key_fingerprint
    key = req.tms_api_key.strip()
    if not key.isascii() or not key.isprintable():  # cannot be sent in a header, so it cannot be a TMS key
        raise HTTPException(401, "TMS rejected the API key")
    known = db.scalar(select(Tenant.id).where(Tenant.key_fingerprint == key_fingerprint(key))) is not None
    tenant = get_or_create_tenant(db, key, label="eval")
    try:
        async with make_client(req.tms_api_key.strip()) as client:
            conv, opener, _ = await convs.start_conversation(db, tenant, client, req.awb.strip(), source="eval")
    except convs.NotFound as exc:
        raise HTTPException(404, str(exc))
    except InvalidNdr as exc:
        raise HTTPException(502, f"TMS returned an invalid NDR: {exc}")
    except TmsAuthError as exc:
        # A key the TMS rejects leaves nothing behind: otherwise every made-up key would add a tenant row
        # (with the key, encrypted) and the table could be grown without limit.
        db.rollback()
        if not known and db.scalar(select(Shipment.id).where(Shipment.tenant_id == tenant.id).limit(1)) is None:
            db.delete(db.get(Tenant, tenant.id))
            db.commit()
        raise _tms_http_error(exc)
    except TmsError as exc:
        raise _tms_http_error(exc)
    if conv.source != "eval":  # this NDR already has a desk conversation (live, WhatsApp or simulator)
        raise HTTPException(409, "This NDR is already in a conversation handled by the NDR desk")
    return ConversationResponse(conversation_id=eval_id(db, conv), messages=[MessageOut(text=t) for t in opener],
                                state=conv.state, outcome=conv.outcome)


@router.post("/conversations/{conversation_id}/messages", response_model=ConversationResponse)
async def messages(conversation_id: str, req: MessagesRequest, db: Session = Depends(get_db)):
    # Only conversations this API started, and only with the id it handed out. Live, WhatsApp and simulator
    # conversations belong to the desk, and every id is visible in the read-only console: accepting a bare
    # id would let anyone speak as a customer (or as another evaluator) and trigger TMS writes such as an
    # RTO. Same answer as an unknown id, so nothing leaks.
    conv = _eval_conversation(db, conversation_id)
    if conv is None:
        raise HTTPException(404, "Unknown conversation")
    from app.models.entities import Tenant

    tenant = db.get(Tenant, conv.tenant_id)
    from sqlalchemy import func, select

    from app.models.entities import Message
    before = db.scalar(select(func.max(Message.id)).where(Message.conversation_id == conv.id)) or 0
    try:
        api_key = tenant_api_key(tenant)
    except RuntimeError:
        raise HTTPException(409, "The stored TMS key for this conversation can no longer be decrypted (the server's "
                                 "SECRET_KEY changed). Call POST /api/eval/conversations again with the same AWB and "
                                 "tms_api_key: the conversation continues where it was.")
    try:
        async with make_client(api_key) as client:
            replies = await convs.handle_customer_messages(db, conv, [m.text for m in req.messages], client)
    except TmsError as exc:
        raise _tms_http_error(exc)
    db.refresh(conv)
    handled = db.scalars(select(Message).where(Message.conversation_id == conv.id, Message.id > before,
                                               Message.direction == "inbound").order_by(Message.id)).all()
    decisions = [m.nlu["decision"] for m in handled if m.nlu and m.nlu.get("decision")]
    return ConversationResponse(conversation_id=eval_id(db, conv), messages=[MessageOut(text=t) for t in replies],
                                state=conv.state, outcome=conv.outcome, decisions=decisions)
