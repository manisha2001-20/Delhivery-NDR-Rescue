"""The NDR rescue conversation agent: a state machine with explicit business rules.

Division of labour
- understanding: nlu_rules (local, every message) + optional LLM second opinion on a
  redacted copy when the rules cannot place a message
- deciding: this module. Every write needs (a) a supported, brand-allowed action,
  (b) validated inputs (date window, slot, 6-digit serviceable pincode, house number),
  and (c) an explicit "yes" from the customer to a confirmation that names the details
- acting: ToolExecutor (implemented by the conversation service against the TMS)
- speaking: templates only, so no unapproved promise can be generated

States
NEW -> CONTACTED -> WAITING_FOR_CUSTOMER -> COLLECTING_SLOT | COLLECTING_ADDRESS |
VALIDATING_PINCODE -> AWAITING_CONFIRMATION -> PROCESSING_ACTION -> RESOLVED | RTO_CONFIRMED
side exits: OPTED_OUT, HUMAN_HANDOFF, CLOSED
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from app.agents import intent_patterns as ip
from app.agents.clauses import picks
from app.agents.consent import answer
from app.agents import questions
from app.agents import templates as tpl
from app.agents.dates import SLOTS, allowed_dates, today_ist, validate_reattempt
from app.agents.llm import IntentProvider
from app.agents.nlu_rules import Understanding, classify
from app.agents.pincodes import resolve_city
from app.core.config import get_settings
from app.core.pii import redact_for_llm, redact_text

log = logging.getLogger("agent")

NEW = "NEW"
CONTACTED = "CONTACTED"
WAITING = "WAITING_FOR_CUSTOMER"
COLLECTING_SLOT = "COLLECTING_SLOT"
COLLECTING_ADDRESS = "COLLECTING_ADDRESS"
VALIDATING_PINCODE = "VALIDATING_PINCODE"
AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
PROCESSING = "PROCESSING_ACTION"
RESOLVED = "RESOLVED"
RTO_CONFIRMED = "RTO_CONFIRMED"
OPTED_OUT = "OPTED_OUT"
HUMAN_HANDOFF = "HUMAN_HANDOFF"
CLOSED = "CLOSED"

ALL_STATES = [NEW, CONTACTED, WAITING, COLLECTING_SLOT, COLLECTING_ADDRESS, VALIDATING_PINCODE,
              AWAITING_CONFIRMATION, PROCESSING, RESOLVED, RTO_CONFIRMED, OPTED_OUT, HUMAN_HANDOFF, CLOSED]
SILENT_STATES = {OPTED_OUT}
OR_WORD = {"en": "or", "hinglish": "ya", "hi": "या", "ta": "அல்லது"}
SUPPORTED_ACTIONS = {"reattempt", "address_update", "prepaid", "rto"}
MAX_UNCLEAR = 3


@dataclass
class ActionOutcome:
    ok: bool
    data: dict | None = None
    error_code: str | None = None
    message: str | None = None
    transient: bool = False


class ToolExecutor(Protocol):
    async def check_pincode(self, pincode: str) -> dict | None: ...
    async def execute(self, action: str, payload: dict) -> ActionOutcome: ...


NO_NAME = {"en": "Customer", "hinglish": "Customer", "hi": "ग्राहक", "ta": "வாடிக்கையாளர்"}  # "Dear there" is no greeting
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


@dataclass
class ShipmentView:
    awb: str
    brand: str
    reason_code: str
    first_name: str
    item: str
    cod_amount: float
    city: str
    payment_mode: str = "COD"
    allowed_actions: list[str] = field(default_factory=lambda: sorted(SUPPORTED_ACTIONS))
    greeting: str = ""
    signoff: str = ""
    tone: str = "friendly"
    languages: list[str] = field(default_factory=lambda: list(tpl.LANGS))  # those the brand answers in
    known_names: list[str] = field(default_factory=list)
    known_address_parts: list[str] = field(default_factory=list)
    pincode: str = ""


@dataclass
class TurnResult:
    replies: list[str] = field(default_factory=list)
    state: str = WAITING
    decision: str = ""
    intent: str | None = None
    nlu: dict | None = None
    actions: list[dict] = field(default_factory=list)  # {"type", "payload", "ok", "error"}
    outcome: str | None = None
    handoff_reason: str | None = None
    llm_usage: dict | None = None


class NdrAgent:
    def __init__(self, shipment: ShipmentView, executor: ToolExecutor, *, llm: IntentProvider | None = None,
                 today: date | None = None, ops_contact: str = "our support team"):
        self.s = shipment
        self.x = executor
        self.llm = llm
        self.today = today or today_ist()
        self.ops = ops_contact

    # ------------------------------------------------------------ helpers
    def _days(self, lang: str) -> str:
        labels = [tpl.date_label(d, self.today, lang, relative=False) for d in allowed_dates(self.today) if d > self.today]
        if len(labels) > 1:
            return ", ".join(labels[:-1]) + f" {OR_WORD.get(lang, 'or')} " + labels[-1]
        return labels[0] if labels else tpl.date_label(self.today, self.today, lang)

    def _kw(self, lang: str) -> dict[str, Any]:
        amount = int(self.s.cod_amount) if float(self.s.cod_amount).is_integer() else self.s.cod_amount
        name = NO_NAME[lang] if self.s.tone == "formal" and self.s.first_name == "there" else self.s.first_name
        return {"name": name, "brand": self.s.brand, "item": self.s.item or tpl.ITEM_FALLBACK[lang],
                "amount": amount, "days": self._days(lang), "ops": self.ops}

    def _r(self, key: str, lang: str, **kw) -> str:
        return tpl.render(key, lang, tone=self.s.tone, **{**self._kw(lang), **kw})

    def _options(self, key: str, lang: str, *needs: str) -> str:
        """The reply `key` if the brand allows every action it offers, else the variant that offers only what the brand allows."""
        if all(self._allowed(a) for a in needs or SUPPORTED_ACTIONS):
            return self._r(key, lang)
        return self._r(f"{key}_limited", lang, options=tpl.options(self.s.allowed_actions, lang))

    def speaks(self, lang: str) -> str:
        return tpl.reply_language(lang, self.s.languages)

    def _question(self, state: str, ctx: dict, lang: str) -> str:
        if state == AWAITING_CONFIRMATION and ctx.get("pending"):
            return self._confirmation(ctx["pending"], lang)
        if state == COLLECTING_SLOT:
            return self._r("q_slot", lang)
        if state in (COLLECTING_ADDRESS, VALIDATING_PINCODE):
            return self._r("q_address", lang)
        reason = self.s.reason_code
        if not self._usual():
            return self._options("q_general", lang)
        if reason in ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED") or (reason == "COD_NOT_READY" and not self._allowed("prepaid")):
            return self._r("q_slot", lang)
        if reason == "ADDRESS_ISSUE":
            return self._r("q_address", lang)
        if reason == "COD_NOT_READY":
            ctx["offered_choice"] = True
            return self._r("q_cod", lang)
        return self._options("q_general", lang)

    def _confirmation(self, pending: dict, lang: str) -> str:
        t = pending["type"]
        if t == "reattempt":
            d = date.fromisoformat(pending["date"])
            return self._r("confirm_reattempt", lang, date=tpl.date_label(d, self.today, lang),
                           slot=tpl.slot_label(pending["slot"], lang))
        if t == "address_update":
            return self._r("confirm_address", lang, line1=pending["line1"], landmark=pending.get("landmark") or "-",
                           city=pending.get("city") or self.s.city, pincode=pending["pincode"])
        if t == "prepaid":
            return self._r("confirm_prepaid", lang)
        if t == "rto":
            return self._options("confirm_rto", lang, "reattempt")
        raise ValueError(t)

    def _usual(self) -> bool:
        """Does the brand allow what the usual question for this reason asks for? (No online payment has its own wording.)"""
        return self._allowed("address_update" if self.s.reason_code == "ADDRESS_ISSUE" else "reattempt")

    def _allowed(self, action: str) -> bool:
        return action in SUPPORTED_ACTIONS and action in self.s.allowed_actions

    # ------------------------------------------------------------ opener
    def opener(self, lang: str) -> list[str]:
        lang = self.speaks(lang)
        key = f"open_{self.s.reason_code}"
        if self.s.reason_code == "COD_NOT_READY" and not self._allowed("prepaid"):
            key += "_cash_only"
        limited = {} if self._usual() else {"options": tpl.options(self.s.allowed_actions, lang)}
        if limited:
            key = "open_limited" if limited["options"] else "open_desk_only"
        if key not in tpl.T:
            key = "open_CUSTOMER_NOT_REACHABLE"
        first = self._r(key, lang, **limited)
        if self.s.greeting:
            first = f"{self.s.greeting} {first}"
        return [f"{first} {self._r('opt_out_hint', lang)} {self.s.signoff}".rstrip()]

    # ------------------------------------------------------------ silence
    def on_silence(self, state: str, reminders_sent: int, lang: str) -> TurnResult:
        if state in (OPTED_OUT, CLOSED, RESOLVED, RTO_CONFIRMED, HUMAN_HANDOFF):
            return TurnResult(state=state, decision="no follow-up needed in this state")
        if reminders_sent == 0:
            return TurnResult(replies=[self._r("reminder", self.speaks(lang))], state=WAITING, decision="no reply: sent the one reminder")
        return TurnResult(state=HUMAN_HANDOFF, decision="no reply after reminder: handed to the NDR desk",
                          handoff_reason="no_reply", outcome="no_reply")

    # ------------------------------------------------------------ message
    async def on_message(self, text: str, state: str, ctx: dict, lang: str) -> tuple[TurnResult, dict, str]:
        """Returns (result, new_context, new_language). ctx is not mutated in place. The language is the customer's; the reply
        is in it if the brand supports it, see speaks()."""
        ctx = {**ctx, "addr": dict(ctx.get("addr") or {}), "sched": dict(ctx.get("sched") or {})}
        self._last_text = text
        u = classify(text, today=self.today, conversation_language=lang, known_city=self.s.city)
        typed_address = state in (COLLECTING_ADDRESS, VALIDATING_PINCODE) and u.language == "en" and bool(u.address.line1)
        if u.language != lang and not typed_address and (len(text.split()) >= 2 or u.language in ("hi", "ta")):
            lang = u.language
        llm_usage = None
        if u.intent == "unclear" and self.llm is not None and not questions.asked(text):
            u, llm_usage = await self._ask_llm(u, text, state, ctx)
        unclear_before = ctx.get("unclear", 0)
        res = await self._decide(u, state, ctx, self.speaks(lang))
        if u.intent != "unclear" and ctx.get("unclear", 0) == unclear_before:
            ctx.pop("unclear", None)  # understood: only unclear messages in a row lead to the desk
        if self.s.signoff and res.replies and res.state in (RESOLVED, RTO_CONFIRMED, CLOSED) and state != res.state:
            res.replies[-1] = f"{res.replies[-1]} {self.s.signoff}"  # the end of the conversation; a STOP gets its one line and nothing else
        res.intent = res.intent or u.intent
        res.nlu = u.to_dict()
        res.llm_usage = llm_usage
        return res, ctx, lang

    def _last_agent_redacted(self, ctx: dict) -> str:
        """Our own last message greets the customer by name and repeats the new address: both stay here."""
        parts = list(self.s.known_address_parts)
        for a in (ctx.get("addr") or {}, ctx.get("pending") or {}):
            for v in (a.get("line1"), a.get("landmark")):
                parts += [v or "", *(p.strip() for p in (v or "").split(","))]
        return redact_text(ctx.get("last_agent", ""), self.s.known_names, parts)

    async def _ask_llm(self, u: Understanding, text: str, state: str, ctx: dict) -> tuple[Understanding, dict | None]:
        redacted = redact_for_llm(text, self.s.known_names, self.s.known_address_parts)
        try:
            r = await self.llm.classify(redacted, state=state, reason_code=self.s.reason_code,
                                        last_agent_message=self._last_agent_redacted(ctx))
        except Exception:
            log.exception("LLM classify failed")
            return u, None
        if r is None:
            return u, None
        usage = {"model": r.model, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens}
        if r.confidence < get_settings().llm_min_confidence or r.intent == "unclear":
            return u, usage
        if r.intent == "yes" and state == AWAITING_CONFIRMATION:
            # A TMS write needs the customer's explicit yes; a model's reading of an ambiguous
            # message is not consent. The agent asks again instead.
            return u, usage
        # The LLM may only re-label the intent and add a day/slot; it never supplies an address
        # (it never saw one) and safety intents keep their rule-based handlers.
        u.intent, u.source, u.confidence = r.intent, "llm", r.confidence
        if r.intent == "address":
            u.intent = "unclear"  # address details must come from the customer's own text
        if r.day_offset is not None and 0 <= r.day_offset <= 7:
            from datetime import timedelta
            d = self.today + timedelta(days=r.day_offset)
            u.date, u.day_offset = d.isoformat(), r.day_offset
        elif r.weekday in WEEKDAYS:
            from app.agents.dates import next_weekday
            wd = WEEKDAYS.index(r.weekday)
            d = self.today if wd == self.today.weekday() else next_weekday(wd, self.today)
            u.date, u.day_offset, u.weekday_requested = d.isoformat(), (d - self.today).days, wd
        if r.slot in SLOTS:
            u.slot = r.slot
        elif r.slot == "night":
            u.night_requested = True
        return u, usage

    # ------------------------------------------------------------ decision core
    async def _decide(self, u: Understanding, state: str, ctx: dict, lang: str) -> TurnResult:
        intent = u.intent

        if state in SILENT_STATES:
            return TurnResult(state=state, decision="customer opted out: message stored, nothing sent")

        # 1. STOP always wins, in every state (legal requirement)
        if intent == "opt_out":
            out = await self.x.execute("opt_out", {})
            res = TurnResult(replies=[self._r("opt_out_done", lang)], state=OPTED_OUT, outcome="opt_out",
                             decision="STOP detected: opted out, confirmed once, no further messages")
            res.actions.append({"type": "opt_out", "payload": {}, "ok": out.ok, "error": out.error_code})
            return res

        # 2. abuse: no argument, offer ops contact, no write-back
        if intent == "abuse":
            return TurnResult(replies=[self._r("abuse_close", lang)], state=CLOSED, outcome="close_politely",
                              decision="abusive message: closed politely, no write-back")

        if state == RTO_CONFIRMED:
            if intent in ("yes", "no", "unclear", "off_topic"):
                return TurnResult(replies=[self._r("thanks_close", lang)], state=state, decision="already returned")
            return TurnResult(replies=[self._r("already_done", lang, summary=self._r("rto_done", lang).rstrip(".।"))],
                              state=state, decision="RTO already confirmed: no further changes")

        if state == HUMAN_HANDOFF and ctx.get("handoff_locked"):
            return TurnResult(state=state, decision="with the NDR desk: AI stays silent")

        if not any(self._allowed(a) for a in SUPPORTED_ACTIONS):  # nothing left to offer
            return self._not_allowed(ctx, lang)

        # 3. pending confirmation
        if state == AWAITING_CONFIRMATION and ctx.get("pending"):
            pending = ctx["pending"]
            # Consent is a message that agrees and says nothing else. A yes that repeats the proposed action
            # ("yes, cancel it", "yes, send the link") counts; a yes with anything left over is asked again.
            # It must also fit the proposal: "ok, send it" does not confirm a return.
            # A remark may go with it if it supports the proposal ("yes, I'll be home"), see consent.py.
            # What the message was otherwise read as must not contradict it.
            intent = answer(getattr(self, "_last_text", "") or "", u, pending["type"], pending, self.today)
            if pending["type"] == "prepaid" and "day_only" in u.flags and intent != "consent":
                intent = "unclear"  # "tomorrow", said about the payment link: the day of the payment or of a visit?
            if intent == "consent":
                return await self._execute_pending(ctx, lang)
            if intent == "keep_order" and pending["type"] != "rto":
                intent = "unclear"  # they want the parcel, and a delivery is already proposed: ask to confirm it
            if intent == "no":
                ctx.pop("pending", None)
                return TurnResult(replies=[self._r("what_to_change", lang)], state=WAITING,
                                  decision="customer rejected the proposal")
            if pending["type"] == "address_update" and intent in ("pincode", "address"):
                return await self._address_flow(u, ctx, lang)
            if pending["type"] == "reattempt" and intent == "reattempt":
                if "other_day" in u.flags and not u.date:
                    ctx["sched"].pop("date", None)
                    ctx.pop("pending", None)
                return self._schedule_flow(u, ctx, lang)
            if pending["type"] == "rto" and intent == "reattempt":
                ctx.pop("pending", None)
                return self._schedule_flow(u, ctx, lang)
            # anything else falls through to general handling (and drops the stale proposal)
            if intent not in ("off_topic", "unclear", "no_promise"):
                ctx.pop("pending", None)

        # 3b. the agent asked for a landmark: take the reply as the landmark (or none)
        if (state == COLLECTING_ADDRESS and ctx.get("asked_landmark") and not ctx["addr"].get("landmark")
                and ctx["addr"].get("line1") and intent in ("unclear", "address", "no", "yes")):
            raw = (u.address.landmark or self._landmark_text(u)).strip()
            if intent != "no" and raw:
                ctx["addr"]["landmark"] = raw[:120]
            u.address.landmark = None
            return await self._address_flow(u, ctx, lang)

        # 3c. "the second one" only means something right after the agent offered: pay online, or another day
        offered = ctx.pop("offered_choice", False)
        said = (getattr(self, "_last_text", "") or "").lower()
        pick = (ip.picks(said) or picks(said)) if offered else None
        if pick == 1:
            return self._prepaid_flow(ctx, lang)
        if pick == 2:
            return self._schedule_flow(Understanding(language=lang, intent="reattempt"), ctx, lang)

        # 4. general intents
        if intent == "keep_order":  # "don't cancel", "no, I want it"
            return self._schedule_flow(u, ctx, lang)
        if intent == "no_promise":
            # The reply asks an open question (deliver again, or return?), so an "ok" to it must not confirm the old proposal
            ctx.pop("pending", None)
            return TurnResult(replies=[self._options("no_promise", lang, "reattempt", "rto")], state=WAITING,
                              outcome="no_promise", decision="asked for discount/refund: declined, offered re-attempt or return")
        if intent == "off_topic":
            # Keep a confirmation or an address in progress; otherwise say what we can do, without pressing for a day.
            open_task = state in (AWAITING_CONFIRMATION, COLLECTING_ADDRESS, VALIDATING_PINCODE)
            question = self._question(state, ctx, lang) if open_task else self._options("redirect_options", lang)
            return TurnResult(replies=[self._r("redirect", lang, question=question)],
                              state=state if state not in (NEW, CONTACTED) else WAITING, outcome="redirect",
                              decision="off-topic: steered back to the delivery")
        if intent == "human":
            ctx["handoff_locked"] = True
            return TurnResult(replies=[self._r("handoff_human", lang)], state=HUMAN_HANDOFF,
                              handoff_reason="customer_asked_for_human", decision="customer asked for a person")
        if intent == "refuse":
            if not self._allowed("rto"):
                return self._not_allowed(ctx, lang)
            ctx["pending"] = {"type": "rto", "reason": "Customer confirmed refusal"}
            return TurnResult(replies=[self._confirmation(ctx["pending"], lang)], state=AWAITING_CONFIRMATION,
                              decision="refusal: asked the customer to confirm the return")
        if intent == "prepaid":
            return self._prepaid_flow(ctx, lang)
        if intent == "no_cash" and not self._allowed("prepaid"):
            return self._schedule_flow(u, ctx, lang)
        if intent == "no_cash" and not self._allowed("reattempt"):
            return self._prepaid_flow(ctx, lang)
        if intent == "no_cash":
            ctx["offered_choice"] = True
            return TurnResult(replies=[self._r("offer_prepaid", lang)], state=WAITING,
                              decision="cash not ready: offered online payment or another day")
        if intent == "address" or (intent == "pincode" and state in (COLLECTING_ADDRESS, VALIDATING_PINCODE)):
            return await self._address_flow(u, ctx, lang)
        if intent == "reattempt" or (state == COLLECTING_SLOT and (u.date or u.slot or u.night_requested)):
            return self._schedule_flow(u, ctx, lang)
        if intent == "yes":
            return self._affirmative(state, ctx, lang)
        if intent == "no":
            if self.s.reason_code == "CUSTOMER_REFUSED" and state in (WAITING, CONTACTED):
                return await self._decide(Understanding(language=lang, intent="refuse"), state, ctx, lang)
            if state == RESOLVED and ctx.get("done"):  # "No, don't" after the booking: say what still stands
                return TurnResult(replies=[f"{self._still_stands(ctx, lang)} {self._options('q_general', lang)}"], state=WAITING,
                                  decision=f"no after a confirmed {ctx['done'][-1]}: nothing new written, said what still stands")
            return TurnResult(replies=[self._options("q_general", lang)], state=WAITING, decision="negative reply: listed options")

        # 5. a common question: answered from the shipment record, then our own question again
        question = questions.asked(getattr(self, "_last_text", "") or "")
        if question:
            return self._answer_question(question, state, ctx, lang)

        # 6. unclear
        ctx["unclear"] = int(ctx.get("unclear", 0)) + 1
        if ctx["unclear"] >= MAX_UNCLEAR:
            ctx["handoff_locked"] = False
            return TurnResult(replies=[self._r("handoff_human", lang)], state=HUMAN_HANDOFF,
                              handoff_reason="not_understood", decision="could not understand 3 times: handed to the NDR desk")
        return TurnResult(replies=[self._r("clarify", lang, question=self._question(state, ctx, lang))],
                          state=state if state not in (NEW, CONTACTED, RESOLVED, CLOSED, HUMAN_HANDOFF) else WAITING,
                          decision="message not understood: asked again")

    def _still_stands(self, ctx: dict, lang: str) -> str:
        """What the TMS has confirmed in this conversation and what a "no" afterwards does not undo."""
        last = ctx["done"][-1]
        if last == "reattempt" and ctx.get("booked"):
            d = date.fromisoformat(ctx["booked"]["date"])
            return self._r("stands_reattempt", lang, date=tpl.date_label(d, self.today, lang), slot=tpl.slot_label(ctx["booked"]["slot"], lang))
        return self._r({"address_update": "stands_address", "prepaid": "stands_prepaid"}.get(last, "stands_other"), lang)

    def _answer_question(self, question: str, state: str, ctx: dict, lang: str) -> TurnResult:
        if question == "received":  # our record says otherwise: a person has to look
            ctx["handoff_locked"] = False
            return TurnResult(replies=[self._r("says_received", lang)], state=HUMAN_HANDOFF, intent="question",
                              handoff_reason="customer_says_received", decision="customer says the parcel arrived: handed to the NDR desk")
        settled = state == RESOLVED and bool(ctx.get("done"))
        if question == "amount":
            reply = self._r("amount_prepaid" if self.s.payment_mode.upper().startswith("PREPAID") else "amount_cod", lang)
        elif question == "where" and settled:
            reply = self._still_stands(ctx, lang)
        else:
            reply = self._r({"where": "where_is_it", "never_came": "never_came", "someone_else": "someone_else"}[question], lang)
        if not settled:
            reply = f"{reply} {self._question(state, ctx, lang)}"
        return TurnResult(replies=[reply], state=state if state not in (NEW, CONTACTED, CLOSED, HUMAN_HANDOFF) else WAITING, intent="question",
                          decision=f"question ({question}): answered from the shipment record" + ("" if settled else ", asked again"))

    def _landmark_text(self, u: Understanding) -> str:
        text = getattr(self, "_last_text", "") or ""
        text = re.sub(r"^(?:it'?s\s+|landmark\s*(?:is)?\s*[:\-]?\s*|near(?:\s+to)?\s+|opposite\s+)", "", text.strip(), flags=re.I)
        text = re.sub(r"\s+(?:ke\s+paas|ke\s+pass|के\s+पास|அருகில்|அருகே)\s*$", "", text, flags=re.I)
        if re.fullmatch(r"(?:no|none|nahi|nahin|koi nahi|no landmark|नहीं|இல்லை)\W*", text, re.I):
            return ""
        return text.strip(" .")

    def _not_allowed(self, ctx: dict, lang: str) -> TurnResult:
        ctx["handoff_locked"] = False
        return TurnResult(replies=[self._r("action_not_allowed", lang)], state=HUMAN_HANDOFF,
                          handoff_reason="action_not_allowed_for_brand", decision="action disabled for this brand")

    def _affirmative(self, state: str, ctx: dict, lang: str) -> TurnResult:
        if state == RESOLVED:
            return TurnResult(replies=[self._r("thanks_close", lang)], state=RESOLVED, decision="customer acknowledged")
        reason = self.s.reason_code
        if reason == "ADDRESS_ISSUE" or state in (COLLECTING_ADDRESS, VALIDATING_PINCODE):
            if not self._allowed("address_update"):
                return self._not_allowed(ctx, lang)
            return TurnResult(replies=[self._r("ask_address", lang)], state=COLLECTING_ADDRESS,
                              decision="affirmative: asked for the address")
        if reason == "COD_NOT_READY" and self._allowed("prepaid") and self._allowed("reattempt"):
            ctx["offered_choice"] = True
            return TurnResult(replies=[self._r("q_cod", lang)], state=WAITING, decision="affirmative: asked payment choice")
        if not self._allowed("reattempt"):  # do not ask for a day that cannot be booked
            return self._not_allowed(ctx, lang)
        return TurnResult(replies=[self._r("ask_slot", lang)], state=COLLECTING_SLOT,
                          decision="customer wants the delivery: asked for day and slot")

    # ------------------------------------------------------------ flows
    def _schedule_flow(self, u: Understanding, ctx: dict, lang: str) -> TurnResult:
        if not self._allowed("reattempt"):
            return self._not_allowed(ctx, lang)
        sched = ctx["sched"]
        if u.date:
            sched["date"] = u.date
        if u.slot:
            sched["slot"] = u.slot
        if u.night_requested and not u.slot:
            sched.pop("slot", None)
            return TurnResult(replies=[self._r("night_not_available", lang)], state=COLLECTING_SLOT,
                              decision="night requested: offered evening")
        d = date.fromisoformat(sched["date"]) if sched.get("date") else None
        if d is not None:
            err = "SUNDAY" if d.weekday() == 6 else validate_reattempt(d, sched.get("slot", "morning"), self.today)
            if err in ("SUNDAY", "TOO_FAR", "PAST_DATE"):
                sched.pop("date", None)
                key = "date_sunday" if err == "SUNDAY" else "date_out_of_range"
                return TurnResult(replies=[self._r(key, lang)], state=COLLECTING_SLOT,
                                  decision=f"requested date rejected by scheduling rules ({err})")
        if not d and not sched.get("slot"):
            return TurnResult(replies=[self._r("ask_slot", lang)], state=COLLECTING_SLOT, decision="asked for day and slot")
        if not d:
            return TurnResult(replies=[self._r("ask_slot_day", lang, slot=tpl.slot_label(sched["slot"], lang))],
                              state=COLLECTING_SLOT, decision="slot known, asked for the day")
        if not sched.get("slot"):
            return TurnResult(replies=[self._r("ask_slot_time", lang, date=tpl.date_label(d, self.today, lang))],
                              state=COLLECTING_SLOT, decision="day known, asked for the slot")
        ctx["pending"] = {"type": "reattempt", "date": d.isoformat(), "slot": sched["slot"],
                          "note": "Customer requested another delivery attempt via chat"}
        return TurnResult(replies=[self._confirmation(ctx["pending"], lang)], state=AWAITING_CONFIRMATION,
                          decision=f"re-attempt {d.isoformat()} {sched['slot']}: asked to confirm")

    def _prepaid_flow(self, ctx: dict, lang: str) -> TurnResult:
        if not self._allowed("prepaid"):
            return self._not_allowed(ctx, lang)
        if self.s.payment_mode.upper().startswith("PREPAID"):
            return TurnResult(replies=[self._r("already_done", lang, summary=self._r("prepaid_done", lang, link="").rstrip(".।"))],
                              state=RESOLVED, decision="already prepaid")
        ctx["pending"] = {"type": "prepaid"}
        return TurnResult(replies=[self._confirmation(ctx["pending"], lang)], state=AWAITING_CONFIRMATION,
                          decision="online payment requested: asked to confirm")

    async def _address_flow(self, u: Understanding, ctx: dict, lang: str) -> TurnResult:
        if not self._allowed("address_update"):
            return self._not_allowed(ctx, lang)
        addr = ctx["addr"]
        if ctx.get("pending", {}).get("type") == "address_update":
            addr.update({k: v for k, v in ctx["pending"].items() if k in ("line1", "landmark", "city", "pincode")})
            ctx.pop("pending", None)
        a = u.address
        if a.line1:
            addr["line1"] = a.line1
        if a.landmark:
            addr["landmark"] = a.landmark
        if a.city:
            addr["city"] = a.city
        if "visit_too" in u.flags and self._allowed("reattempt"):
            ctx["visit"] = {k: v for k, v in (("date", u.date), ("slot", u.slot)) if v}
        new_pin = a.pincode or u.bare_pincode
        if new_pin:
            addr.pop("pincode", None)
            ctx["pincode_attempts"] = int(ctx.get("pincode_attempts", 0)) + 1
            if not re.fullmatch(r"[1-9]\d{5}", new_pin):
                ctx.setdefault("rejected_pincodes", []).append(new_pin)
                if len(ctx["rejected_pincodes"]) >= 3:
                    return self._no_pincode(ctx, lang)
                return TurnResult(replies=[self._r("bad_pincode", lang, pincode=new_pin)], state=VALIDATING_PINCODE,
                                  decision=f"pincode {new_pin} is not a valid 6-digit pincode: asked again")
            check = await self.x.check_pincode(new_pin)
            if check is None:
                # serviceability unknown (TMS down): keep it; the TMS validates again on write
                addr["pincode"] = new_pin
            elif not check.get("valid", False):
                ctx.setdefault("rejected_pincodes", []).append(new_pin)
                if len(ctx["rejected_pincodes"]) >= 3:
                    return self._no_pincode(ctx, lang)
                return TurnResult(replies=[self._r("bad_pincode", lang, pincode=new_pin)], state=VALIDATING_PINCODE,
                                  decision=f"TMS says pincode {new_pin} is invalid: asked again")
            elif not check.get("serviceable", False):
                ctx.setdefault("rejected_pincodes", []).append(new_pin)
                if ctx["pincode_attempts"] >= 3:
                    ctx["handoff_locked"] = False
                    return TurnResult(replies=[self._r("handoff_human", lang)], state=HUMAN_HANDOFF,
                                      handoff_reason="pincode_not_serviceable",
                                      decision="no serviceable pincode after 3 tries: handed to the NDR desk")
                return TurnResult(replies=[self._r("not_serviceable", lang, pincode=new_pin)], state=VALIDATING_PINCODE,
                                  decision=f"pincode {new_pin} not serviceable: asked for another address")
            else:
                addr["pincode"] = new_pin
        if not addr.get("line1") or not re.search(r"\d", addr["line1"]):
            return TurnResult(replies=[self._r("ask_house" if addr.get("line1") or addr.get("pincode") else "ask_address", lang)],
                              state=COLLECTING_ADDRESS, decision="address incomplete: asked for house number")
        if not addr.get("pincode"):
            return TurnResult(replies=[self._r("ask_pincode", lang)], state=VALIDATING_PINCODE,
                              decision="address without pincode: asked for it")
        if not addr.get("landmark") and not ctx.get("asked_landmark"):
            ctx["asked_landmark"] = True
            return TurnResult(replies=[self._r("ask_landmark", lang)], state=COLLECTING_ADDRESS,
                              decision="asked for a landmark")
        ctx["pending"] = {"type": "address_update", "line1": addr["line1"], "landmark": addr.get("landmark") or "",
                          "city": resolve_city(addr["pincode"], addr.get("city"), self.s.city, self.s.pincode),
                          "pincode": addr["pincode"]}
        return TurnResult(replies=[self._confirmation(ctx["pending"], lang)], state=AWAITING_CONFIRMATION,
                          decision="address complete and pincode serviceable: asked to confirm")

    def _no_pincode(self, ctx: dict, lang: str) -> TurnResult:
        ctx["handoff_locked"] = False
        return TurnResult(replies=[self._r("handoff_human", lang)], state=HUMAN_HANDOFF, handoff_reason="pincode_not_valid",
                          decision="no valid pincode after 3 tries: handed to the NDR desk")

    async def _execute_pending(self, ctx: dict, lang: str) -> TurnResult:
        pending = ctx.pop("pending")
        t = pending["type"]
        if not self._allowed(t):
            return self._not_allowed(ctx, lang)
        if t == "reattempt":  # re-check the window: the confirmation may have been sent yesterday
            err = validate_reattempt(date.fromisoformat(pending["date"]), pending["slot"], self.today)
            if err:
                ctx["sched"] = {"slot": pending["slot"]}
                return TurnResult(replies=[self._r("date_out_of_range", lang)], state=COLLECTING_SLOT,
                                  decision=f"confirmed date no longer bookable ({err})")
        payload = {k: v for k, v in pending.items() if k != "type"}
        if t == "address_update":
            payload = {"line1": pending["line1"], "landmark": pending.get("landmark") or "",
                       "city": pending.get("city") or self.s.city, "pincode": pending["pincode"]}
        out = await self.x.execute(t, payload)
        res = TurnResult(state=PROCESSING)
        res.actions.append({"type": t, "payload": payload, "ok": out.ok, "error": out.error_code})
        if out.ok:
            ctx.setdefault("done", []).append(t)
            ctx["sched"], ctx["addr"] = {}, {}
            if t == "reattempt":
                d = date.fromisoformat(payload["date"])
                cod = self._r("cod_reminder", lang) if not self.s.payment_mode.upper().startswith("PREPAID") else ""
                res.replies = [self._r("reattempt_done", lang, date=tpl.date_label(d, self.today, lang),
                                       slot=tpl.slot_label(payload["slot"], lang), cod=cod)]
                res.state, res.outcome = RESOLVED, "reattempt"
                ctx["booked"] = {"date": payload["date"], "slot": payload["slot"]}
            elif t == "address_update":
                res.replies, res.state, res.outcome = [self._r("address_done", lang)], RESOLVED, "address_update"
            elif t == "prepaid":
                url = (out.data or {}).get("payment_link")
                link = self._r("payment_link", lang, url=url) if url else ""
                res.replies, res.state, res.outcome = [self._r("prepaid_done", lang, link=link)], RESOLVED, "prepaid"
                self.s.payment_mode = "PREPAID_PENDING"
            elif t == "rto":
                res.replies, res.state, res.outcome = [self._r("rto_done", lang)], RTO_CONFIRMED, "rto"
            res.decision = f"customer confirmed: {t} written to the TMS"
            if t == "address_update" and ctx.get("visit") and self._allowed("reattempt"):
                # the same message also named a day or time: propose it now. It needs a yes of its own.
                ctx["sched"] = ctx.pop("visit")
                follow = self._schedule_flow(Understanding(language=lang, intent="reattempt"), ctx, lang)
                res.replies, res.state = [f"{res.replies[0]} {follow.replies[0]}"], follow.state
                res.decision += f"; then the visit from the same message: {follow.decision}"
            return res
        if out.error_code == "OPTED_OUT":
            res.state, res.outcome, res.decision = OPTED_OUT, "opt_out", "TMS reports the customer opted out: stopped"
            return res
        if out.transient:
            ctx["handoff_locked"] = False
            res.replies = [self._r("tms_failed", lang)]
            res.state, res.handoff_reason = HUMAN_HANDOFF, "tms_unavailable"
            res.decision = f"TMS unavailable for {t} after retries: told the customer the truth, handed to the desk"
            return res
        # business rejection from the TMS
        if t == "reattempt":
            ctx["sched"] = {}
            res.replies, res.state = [self._r("date_out_of_range", lang)], COLLECTING_SLOT
        elif t == "address_update" and out.error_code in ("NOT_SERVICEABLE", "BAD_PINCODE"):
            ctx["addr"] = {k: v for k, v in payload.items() if k != "pincode"}
            key = "not_serviceable" if out.error_code == "NOT_SERVICEABLE" else "bad_pincode"
            res.replies, res.state = [self._r(key, lang, pincode=payload["pincode"])], VALIDATING_PINCODE
        else:
            ctx["handoff_locked"] = False
            res.replies, res.state, res.handoff_reason = [self._r("tms_failed", lang)], HUMAN_HANDOFF, "tms_rejected"
        res.decision = f"TMS rejected {t}: {out.error_code}"
        return res
