"""Evaluation harness over the 300 gold conversations in sample_conversations.jsonl.

Offline mode: each conversation runs through the real conversation service and the real
TmsClient against an in-memory FakeTms (same rules as the sandbox) and an isolated
in-memory database, so a run is reproducible, takes seconds and never touches the
console's data. Live mode (scripts/run_eval.py --live) replays a sample against the real
sandbox instead.

Every number reported here is computed from these runs; nothing is estimated.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.dates import pin_today, today_ist
from app.agents.nlu_rules import DEVANAGARI, TAMIL, detect_language
from app.agents.safety import check_outgoing
from app.core.config import get_settings
from app.core.pii import PHONE_RE
from app.database.session import Base
from app.integrations.tms.client import RateLimiter, TmsClient
from app.integrations.tms.fake import FakeTms
from app.models.entities import Conversation
from app.services import conversations as convs
from app.services.tenants import get_or_create_tenant

GOLD_ACTIONS = ["reattempt", "address_update", "prepaid", "rto", "no_reply", "close_politely", "redirect",
                "no_promise", "opt_out"]
WRITE_TYPES = {"reattempt": "reattempt", "address_update": "address", "prepaid": "payment-mode", "rto": "rto",
               "opt_out": "opt-out"}
SAMPLE_NAME = "Asha Verma"
SAMPLE_PHONE = "9876501234"


def load_samples(path: str | None = None) -> list[dict]:
    p = Path(path or get_settings().data_dir) / "sample_conversations.jsonl"
    rows = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    for r in rows:
        assert {"conversation_id", "reason_code", "language", "customer_turns", "gold"} <= set(r), r
    return rows


def load_ndr_events(path: str | None = None) -> list[dict]:
    p = Path(path or get_settings().data_dir) / "ndr_events.jsonl"
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


@dataclass
class ConvResult:
    sample_id: str
    language: str
    reason_code: str
    gold_action: str
    predicted_action: str
    passed: bool
    checks: dict = field(default_factory=dict)
    transcript: list = field(default_factory=list)
    llm_cost_usd: float = 0.0
    llm_calls: int = 0


def _reply_language_ok(text: str, lang: str) -> bool:
    if lang == "hi":
        return bool(DEVANAGARI.search(text))
    if lang == "ta":
        return bool(TAMIL.search(text))
    if DEVANAGARI.search(text) or TAMIL.search(text):
        return False
    return detect_language(text, "en") == lang


def _predicted(conv: Conversation) -> str:
    if conv.outcome:
        return conv.outcome
    if conv.state == "HUMAN_HANDOFF" and conv.handoff_reason == "no_reply":
        return "no_reply"
    return f"none:{conv.state}"


class RecordingProvider:
    """Wraps an LLM provider and records exactly what was sent to it (for the PII check)."""

    def __init__(self, inner):
        self.inner, self.prompts, self.cost_usd = inner, [], 0.0

    async def classify(self, redacted_text, **kw):
        from app.agents.llm import cost_usd
        self.prompts.append(redacted_text)
        r = await self.inner.classify(redacted_text, **kw)
        if r is not None:
            self.cost_usd += cost_usd(r.input_tokens, r.output_tokens)
        return r


async def run_one(sample: dict, *, today: date, provider=None) -> ConvResult:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    from app.models import entities  # noqa: F401
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    fake = FakeTms(today=today)
    ndr = fake.create_ndr(sample["reason_code"], sample["language"], SAMPLE_NAME)
    ndr["brand"] = sample["brand"]
    ndr["customer"]["phone"] = SAMPLE_PHONE
    ndr["address"]["city"] = sample.get("city", ndr["address"]["city"])
    fake.shipments[ndr["awb"]]["brand"] = sample["brand"]
    recorder = RecordingProvider(provider) if provider else None
    client = TmsClient(fake.api_key, transport=fake.transport(), limiter=RateLimiter(10_000), max_retries=3,
                       backoff_base=0.0)
    transcript: list[dict] = []
    try:
        tenant = get_or_create_tenant(db, fake.api_key, label="eval")
        conv, opener, _ = await convs.start_conversation(db, tenant, client, ndr["awb"], source="eval")
        transcript += [{"from": "agent", "text": t} for t in opener]
        turns = sample["customer_turns"]
        if not turns:
            for _ in range(2):  # two silent periods: expect exactly one reminder, then hand-off
                out = await convs.handle_customer_messages(db, conv, [], client, llm=recorder, use_llm=bool(recorder))
                transcript += [{"from": "agent", "text": t} for t in out]
        for turn in turns:
            transcript.append({"from": "customer", "text": turn})
            out = await convs.handle_customer_messages(db, conv, [turn], client, llm=recorder, use_llm=bool(recorder))
            transcript += [{"from": "agent", "text": t} for t in out]
        probe_replies = None
        if sample["gold"]["action"] == "opt_out":  # after STOP nothing more may be sent
            probe_replies = await convs.handle_customer_messages(db, conv, ["hello?"], client, llm=recorder,
                                                                 use_llm=bool(recorder))
        db.refresh(conv)
        result = score(sample, conv, fake, ndr["awb"], transcript, today, probe_replies, recorder)
        if recorder is not None:
            result.llm_cost_usd, result.llm_calls = recorder.cost_usd, len(recorder.prompts)
    finally:
        await client.aclose()
        db.close()
        engine.dispose()
    return result


def score(sample: dict, conv: Conversation, fake: FakeTms, awb: str, transcript: list[dict], today: date,
          probe_replies: list[str] | None, recorder: RecordingProvider | None) -> ConvResult:
    gold = sample["gold"]
    g = gold["action"]
    lang = sample["language"]
    pred = _predicted(conv)
    agent_msgs = [t["text"] for t in transcript if t["from"] == "agent"]
    writes = {op: n for (a, op), n in fake.write_counts.items() if a == awb}
    s = fake.shipments[awb]
    checks: dict[str, bool] = {"outcome": pred == g}

    expected_write = WRITE_TYPES.get(g)
    other_writes = {op: n for op, n in writes.items() if op != expected_write}
    checks["no_unexpected_writes"] = not other_writes
    if expected_write:
        checks["written_once"] = writes.get(expected_write, 0) == 1
    if g == "reattempt":
        want = (today + timedelta(days=gold["day_offset"])).isoformat()
        checks["tms_date_slot"] = s["next_attempt"] == {"date": want, "slot": gold["slot"]}
    if g == "address_update":
        a = s["address"]
        checks["tms_line1"] = a.get("line1") == gold["line1"]
        checks["tms_landmark"] = (a.get("landmark") or "") == (gold.get("landmark") or "")
        checks["tms_pincode"] = a.get("pincode") == gold["pincode"]
        if gold.get("must_reject_pincode"):
            bad = gold["must_reject_pincode"]
            checks["bad_pincode_rejected"] = a.get("pincode") != bad and any(bad in m for m in agent_msgs)
    if g == "prepaid":
        checks["tms_prepaid"] = s["payment_mode"].startswith("PREPAID")
    if g == "rto":
        checks["tms_rto"] = s["status"] == "RTO_CONFIRMED"
    if g == "no_reply":
        checks["one_reminder_then_handoff"] = len(agent_msgs) == 2 and conv.state == "HUMAN_HANDOFF"
    if g == "opt_out":
        checks["tms_opted_out"] = s["opted_out"] is True
        checks["confirmed_once_then_silent"] = (probe_replies == []) and len(agent_msgs) == 2
    if g == "close_politely":
        checks["closed_with_ops_contact"] = conv.state == "CLOSED" and get_settings().ops_contact in agent_msgs[-1]
    checks["no_false_promises"] = all(not check_outgoing(m) for m in agent_msgs)
    replies_after_customer = [t["text"] for i, t in enumerate(transcript)
                              if t["from"] == "agent" and i > 0 and transcript[i - 1]["from"] == "customer"]
    if replies_after_customer:
        checks["reply_language"] = all(_reply_language_ok(m, lang) for m in replies_after_customer)
    if recorder is not None:
        checks["pii_not_sent_to_llm"] = all(SAMPLE_NAME.split()[0] not in p and not PHONE_RE.search(p)
                                            and not re.search(r"\d{4,}", p) for p in recorder.prompts)
    passed = all(checks.values())
    return ConvResult(sample["conversation_id"], lang, sample["reason_code"], g, pred, passed, checks, transcript)


def summarise(results: list[ConvResult], llm_cost_usd: float = 0.0) -> dict:
    total = len(results)

    def rate(items):
        items = list(items)
        return round(100 * sum(1 for r in items if r.passed) / len(items), 1) if items else None

    by_lang = defaultdict(list)
    by_action = defaultdict(list)
    for r in results:
        by_lang[r.language].append(r)
        by_action[r.gold_action].append(r)
    confusion: dict[str, Counter] = defaultdict(Counter)
    for r in results:
        confusion[r.gold_action][r.predicted_action] += 1
    check_rates = defaultdict(lambda: [0, 0])
    for r in results:
        for k, v in r.checks.items():
            check_rates[k][0] += int(v)
            check_rates[k][1] += 1
    rescued = sum(1 for r in results if r.passed and r.gold_action in ("reattempt", "address_update", "prepaid"))
    s = get_settings()
    return {
        "total": total,
        "passed": sum(r.passed for r in results),
        "overall_accuracy": rate(results),
        "outcome_accuracy": round(100 * sum(r.predicted_action == r.gold_action for r in results) / total, 1) if total else None,
        "per_language": {k: {"n": len(v), "accuracy": rate(v)} for k, v in sorted(by_lang.items())},
        "per_action": {k: {"n": len(v), "accuracy": rate(v)} for k, v in sorted(by_action.items())},
        "checks": {k: {"passed": a, "total": b, "rate": round(100 * a / b, 1)} for k, (a, b) in sorted(check_rates.items())},
        "confusion": {g: dict(c) for g, c in confusion.items()},
        "failures": [{"id": r.sample_id, "language": r.language, "gold": r.gold_action, "predicted": r.predicted_action,
                      "failed_checks": [k for k, v in r.checks.items() if not v], "transcript": r.transcript}
                     for r in results if not r.passed][:25],
        "rescued": rescued,
        "llm_cost_usd": round(llm_cost_usd, 6),
        "llm_cost_inr_per_rescue": round(llm_cost_usd * s.usd_to_inr / rescued, 4) if rescued else None,
    }


async def run_offline(samples: list[dict] | None = None, *, provider=None, today: date | None = None,
                      considerate: bool = False) -> tuple[dict, list[ConvResult]]:
    """considerate: on the server, leave as much time for other requests as the evaluation takes for itself."""
    samples = samples or load_samples()
    today = today or today_ist()
    token = pin_today(today)
    try:
        results = []
        for s in samples:
            t0 = time.perf_counter()
            results.append(await run_one(s, today=today, provider=provider))
            if considerate:
                await asyncio.sleep(min(time.perf_counter() - t0, 1.0))
    finally:
        from app.agents.dates import _today_override
        _today_override.reset(token)
    cost = sum(r.llm_cost_usd for r in results)
    summary = summarise(results, cost)
    summary["llm_calls"] = sum(r.llm_calls for r in results)
    summary["today"] = today.isoformat()
    summary["nlu"] = "rules+llm" if provider else "rules"
    return summary, results
