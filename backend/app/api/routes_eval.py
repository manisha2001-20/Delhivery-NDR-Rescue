"""Automated-evaluation endpoints. Paths and shapes are fixed by the challenge."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.integrations.tms.client import TmsAuthError, TmsError, TmsUnavailable
from app.models.entities import Conversation
from app.services import conversations as convs
from app.services.ingest import InvalidNdr
from app.services.tenants import get_or_create_tenant, make_client, tenant_api_key

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


class StartRequest(BaseModel):
    awb: str = Field(min_length=1, max_length=40)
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


def _tms_http_error(exc: TmsError) -> HTTPException:
    if isinstance(exc, TmsAuthError):
        return HTTPException(401, "TMS rejected the API key")
    if isinstance(exc, TmsUnavailable):
        return HTTPException(503, f"TMS unavailable after retries: {exc.code}")
    return HTTPException(502, f"TMS error: {exc.code}")


@router.post("/conversations", response_model=ConversationResponse)
async def start(req: StartRequest, db: Session = Depends(get_db)):
    tenant = get_or_create_tenant(db, req.tms_api_key.strip(), label="eval")
    try:
        async with make_client(req.tms_api_key.strip()) as client:
            conv, opener, _ = await convs.start_conversation(db, tenant, client, req.awb.strip(), source="eval")
    except convs.NotFound as exc:
        raise HTTPException(404, str(exc))
    except InvalidNdr as exc:
        raise HTTPException(502, f"TMS returned an invalid NDR: {exc}")
    except TmsError as exc:
        raise _tms_http_error(exc)
    return ConversationResponse(conversation_id=conv.id, messages=[MessageOut(text=t) for t in opener],
                                state=conv.state, outcome=conv.outcome)


@router.post("/conversations/{conversation_id}/messages", response_model=ConversationResponse)
async def messages(conversation_id: str, req: MessagesRequest, db: Session = Depends(get_db)):
    conv = db.get(Conversation, conversation_id)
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
    return ConversationResponse(conversation_id=conv.id, messages=[MessageOut(text=t) for t in replies],
                                state=conv.state, outcome=conv.outcome, decisions=decisions)
