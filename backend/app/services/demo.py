"""Demo records for a console that has too few conversations to show.

Source of the messages: the 300 gold conversations of the challenge pack (data/sample, no personal data) and 24 synthetic
ones (data/demo) for what the pack does not contain: a request for a person, a conditional yes, a withdrawn yes, a changed
slot, doubt, and STOP in the middle. Customers and addresses are invented.

Nothing is made up about the agent: every conversation runs through the real conversation service, against the in-memory
TMS double. No call reaches the TMS, WhatsApp or a phone. The records are marked: source "demo", AWB "DEMO-…", an own tenant
that no background job touches, and the console refuses to change them.

The ids are derived from the conversation id, so a second import finds the records and adds nothing.
"""
from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import ROOT_DIR
from app.integrations.tms.client import RateLimiter, TmsClient
from app.integrations.tms.fake import FakeTms
from app.models.entities import (Action, Conversation, Customer, LlmUsage, Message, NdrEvent, OptOut, Shipment, Tenant,
                                 TimelineEvent, VoiceCall)
from app.services import conversations as convs
from app.services.evaluation import _predicted, load_samples
from app.services.ingest import KNOWN_REASONS
from app.services.tenants import get_or_create_tenant

DEMO_KEY = "demo-records-no-tms-key"
EXTRA = ROOT_DIR / "data" / "demo" / "extra_conversations.jsonl"
_PERSONAL = re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)|[\w.+-]+@[\w-]+\.\w+")
LANGUAGES = {"en", "hi", "hinglish", "ta"}


class DemoDataError(ValueError):
    pass


@dataclass
class Report:
    planned: int = 0
    created: int = 0
    already_there: int = 0
    outcomes: Counter = field(default_factory=Counter)
    problems: list[str] = field(default_factory=list)


def load_demo(samples_dir: str | None = None, extra: Path = EXTRA) -> list[dict]:
    rows = [{**r, "origin": "pack"} for r in load_samples(samples_dir)]
    rows += [{**json.loads(x), "origin": "synthetic"} for x in extra.read_text(encoding="utf-8").splitlines() if x.strip()]
    check_rows(rows)
    return rows


def check_rows(rows: list[dict]) -> None:
    """Refuses the whole import if one row is unusable or holds personal data."""
    ids = Counter(r.get("conversation_id") for r in rows)
    bad = [f"duplicate id {i}" for i, n in ids.items() if n > 1]
    for r in rows:
        cid = r.get("conversation_id")
        if not cid or not re.fullmatch(r"[A-Z0-9]+", cid):
            bad.append(f"invalid id {cid!r}")
        if r.get("reason_code") not in KNOWN_REASONS:
            bad.append(f"{cid}: unknown reason")
        if r.get("language") not in LANGUAGES:
            bad.append(f"{cid}: unknown language")
        if not r.get("brand") or not isinstance(r.get("customer_turns"), list):
            bad.append(f"{cid}: brand or messages missing")
        elif _PERSONAL.search(" ".join(r["customer_turns"])):
            bad.append(f"{cid}: looks like personal data")
        if r.get("origin") == "synthetic" and r.get("synthetic") is not True:
            bad.append(f"{cid}: not marked synthetic")
    if bad:
        raise DemoDataError("; ".join(bad[:10]))


def demo_awb(row: dict) -> str:
    return f"DEMO-{row['conversation_id']}"


def _ndr(row: dict, n: int, fake: FakeTms) -> dict:
    e = fake.create_ndr(row["reason_code"], row["language"], f"Demo Customer {n:03d}")
    fake.ndrs.pop(e["ndr_id"])
    fake.shipments.pop(e["awb"])
    e.update(ndr_id=f"DEMO-NDR-{row['conversation_id']}", awb=demo_awb(row), brand=row["brand"],
             courier_remark="Demo record" if row["origin"] == "pack" else "Demo record (synthetic)")
    e["customer"]["phone"] = f"{n:010d}"  # starts with 0: cannot be a real number
    e["address"].update(line1=f"House {n}, Demo Street", city=row.get("city") or e["address"]["city"])
    return fake.add_ndr(e)


def _as_expected(row: dict, conv: Conversation, writes: list[str]) -> bool:
    if row["origin"] == "pack":
        return _predicted(conv) == row["gold"]["action"]
    want = row["expect"]
    return writes == want["writes"] and all(getattr(conv, k) == want[k] for k in ("state", "outcome") if k in want)


async def import_demo(db: Session, rows: list[dict], *, apply: bool, limit: int | None = None) -> Report:
    """Dry run unless `apply`. A record whose result is not the expected one is removed again and reported."""
    rows = rows[:limit] if limit else rows
    rep = Report(planned=len(rows))
    known = set(db.scalars(select(Shipment.awb).join(Conversation, Conversation.shipment_id == Shipment.id)
                           .where(Conversation.source == "demo")).all())
    rep.already_there = sum(demo_awb(r) in known for r in rows)
    if not apply:
        return rep
    tenant = get_or_create_tenant(db, DEMO_KEY, label="demo")
    for n, row in enumerate(rows, 1):
        if demo_awb(row) in known:
            continue
        fake = FakeTms(api_key=DEMO_KEY)
        raw = _ndr(row, n, fake)
        client = TmsClient(DEMO_KEY, transport=fake.transport(), limiter=RateLimiter(10_000), backoff_base=0.0)
        _remove(db, tenant, demo_awb(row))  # what an interrupted import may have left
        try:
            conv, _, _ = await convs.start_conversation(db, tenant, client, raw["awb"], source="demo", ndr_raw=raw,
                                                        conversation_id=uuid.uuid5(uuid.NAMESPACE_URL, demo_awb(row)).hex)
            for turn in ([[t] for t in row["customer_turns"]] or [[], []]):  # silence twice: a reminder, then the desk
                await convs.handle_customer_messages(db, conv, turn, client, use_llm=False)
        finally:
            await client.aclose()
        db.refresh(conv)
        writes = sorted(op for (_, op), k in fake.write_counts.items() if k)
        if not _as_expected(row, conv, writes):
            rep.problems.append(f"{row['conversation_id']}: {conv.state}/{conv.outcome}, writes {writes}")
            _remove(db, tenant, demo_awb(row))
            continue
        rep.created += 1
        rep.outcomes[conv.outcome or conv.state.lower()] += 1
    return rep


def _remove(db: Session, tenant: Tenant, awb: str | None = None) -> int:
    """Deletes demo records only: always inside the demo tenant."""
    if tenant.label != "demo":
        raise DemoDataError("not the demo tenant")
    q = select(Shipment.id).where(Shipment.tenant_id == tenant.id, Shipment.awb.like("DEMO-%"))
    db.execute(delete(OptOut).where(OptOut.tenant_id == tenant.id, OptOut.awb == awb if awb else OptOut.awb.like("DEMO-%")))
    ships = list(db.scalars(q.where(Shipment.awb == awb) if awb else q).all())
    if not ships:
        return 0
    cids = list(db.scalars(select(Conversation.id).where(Conversation.shipment_id.in_(ships))).all())
    db.execute(delete(TimelineEvent).where(TimelineEvent.shipment_id.in_(ships)))
    db.execute(delete(VoiceCall).where(VoiceCall.shipment_id.in_(ships)))
    db.execute(delete(Action).where(Action.shipment_id.in_(ships)))
    if cids:
        db.execute(delete(LlmUsage).where(LlmUsage.conversation_id.in_(cids)))
        db.execute(delete(Message).where(Message.conversation_id.in_(cids)))
        db.execute(delete(Conversation).where(Conversation.id.in_(cids)))
    customers = list(db.scalars(select(Shipment.customer_id).where(Shipment.id.in_(ships))).all())
    db.execute(delete(NdrEvent).where(NdrEvent.shipment_id.in_(ships)))
    db.execute(delete(Shipment).where(Shipment.id.in_(ships)))
    db.execute(delete(Customer).where(Customer.tenant_id == tenant.id, Customer.id.in_(customers),
                                      Customer.id.not_in(select(Shipment.customer_id))))
    db.commit()
    db.expire_all()
    return len(ships)


def remove_demo(db: Session) -> int:
    tenant = db.scalar(select(Tenant).where(Tenant.label == "demo"))
    return _remove(db, tenant) if tenant else 0


def census(db: Session) -> dict:
    """What the console holds, by origin, and whether the records are sound."""
    def n(q) -> int:
        return db.scalar(q) or 0
    awbs = select(Shipment.awb).group_by(Shipment.tenant_id, Shipment.awb).having(func.count() > 1).subquery()
    demo = select(Tenant.id).where(Tenant.label == "demo")
    return {
        "shipments": n(select(func.count(Shipment.id))), "ndr_events": n(select(func.count(NdrEvent.id))),
        "conversations": n(select(func.count(Conversation.id))), "messages": n(select(func.count(Message.id))),
        "conversations_by_source": {k: v for k, v in db.execute(select(Conversation.source, func.count()).group_by(Conversation.source)).all()},
        "ndrs_by_source": {k: v for k, v in db.execute(select(NdrEvent.source, func.count()).group_by(NdrEvent.source)).all()},
        "duplicate_awbs": n(select(func.count()).select_from(awbs)),
        "shipments_without_ndr": n(select(func.count(Shipment.id)).where(Shipment.id.not_in(select(NdrEvent.shipment_id)))),
        "demo_outside_its_tenant": n(select(func.count(Shipment.id)).where(or_(
            Shipment.awb.like("DEMO-%") & Shipment.tenant_id.not_in(demo), Shipment.awb.not_like("DEMO-%") & Shipment.tenant_id.in_(demo)))),
    }
