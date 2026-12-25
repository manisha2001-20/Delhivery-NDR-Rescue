"""G2: every brand setting reaches the customer, and only that brand's customers. Bewakoof is set one way, boAt another."""
import asyncio
import re
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from app.agents import templates as tpl
from app.agents.agent import SUPPORTED_ACTIONS
from app.agents.safety import check_outgoing
from app.database.session import SessionLocal
from app.models.entities import Brand, Conversation, Message
from app.services import brands as B
from app.services.evaluation import run_offline
from tests.conftest import OPS

FORMAL = {"tone": "formal", "supported_languages": ["en", "hi"], "allowed_actions": ["reattempt", "address_update"],
          "greeting": "Greetings from Bewakoof.", "signoff": "Regards, Team Bewakoof"}
FRIENDLY = {"tone": "friendly", "supported_languages": ["en", "hi", "hinglish", "ta"], "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
            "greeting": "", "signoff": "Cheers, boAt crew"}
TAMIL, HINDI = re.compile("[\u0b80-\u0bff]"), re.compile("[\u0900-\u097f]")


def put(api, name: str, body: dict) -> None:
    bid = next(b["id"] for b in api.get("/api/brands").json() if b["name"] == name)
    assert api.put(f"/api/brands/{bid}", headers=OPS, json=body).status_code == 200


def raw(name: str, **values) -> None:
    """Past the API, as an old import or a hand edit would."""
    db = SessionLocal(); b = db.scalar(select(Brand).where(Brand.name == name))
    for k, v in values.items():
        setattr(b, k, v)
    db.commit(); db.close()


class Chat:
    def __init__(self, api, fake, brand: str, reason: str = "CUSTOMER_NOT_REACHABLE", lang: str = "en"):
        ndr = fake.create_ndr(reason, lang, "Asha Verma")
        self.awb = ndr["awb"]; ndr["brand"] = fake.shipments[self.awb]["brand"] = brand
        r = api.post("/api/eval/conversations", json={"awb": self.awb, "tms_api_key": "tms_fake_key"}).json()
        self.api, self.fake, self.id, self.opener = api, fake, r["conversation_id"], r["messages"][0]["text"]

    def say(self, text: str) -> dict:
        r = self.api.post(f"/api/eval/conversations/{self.id}/messages", json={"messages": [{"text": text}]}).json()
        self.state, self.text = r["state"], " ".join(m["text"] for m in r["messages"])
        return r

    def writes(self) -> dict:
        return {op: n for (awb, op), n in self.fake.write_counts.items() if awb == self.awb and n}


@pytest.fixture()
def two(api, fake):
    put(api, "Bewakoof", FORMAL); put(api, "boAt", FRIENDLY)
    return api, fake


def test_two_brands_side_by_side_keep_their_own_tone_greeting_and_signoff(two):
    a, b = Chat(*two, "Bewakoof"), Chat(*two, "boAt")
    assert a.opener.startswith("Greetings from Bewakoof. Dear Asha, this is Bewakoof") and a.opener.endswith("Regards, Team Bewakoof")
    assert b.opener.startswith("Hi Asha, this is boAt") and b.opener.endswith("Cheers, boAt crew")
    for text in ("tomorrow night", "evening please", "day after tomorrow", "Monday morning", "yes"):  # message by message, in turn
        a.say(text); b.say(text)
        assert "boAt" not in a.text and "Bewakoof" not in b.text and "n't" not in a.text and "'ll" not in a.text
        assert a.state == b.state  # the tone changes words, never decisions
    assert a.writes() == b.writes()


def test_an_action_switched_off_for_one_brand_still_works_for_the_other(two):
    a, b = Chat(*two, "Bewakoof", "COD_NOT_READY"), Chat(*two, "boAt", "COD_NOT_READY")
    assert "pay online" not in a.opener and "When should we come again" in a.opener and "pay online" in b.opener  # not offered, then refused
    for c in (a, b):
        c.say("I want to pay online")
    assert a.state == "HUMAN_HANDOFF" and b.state == "AWAITING_CONFIRMATION"
    for c in (a, b):
        c.say("yes")  # for Bewakoof the assistant goes on with what is allowed: another delivery
    assert a.writes() == {} and b.state == "RESOLVED" and b.writes() == {"payment-mode": 1}
    a, b = Chat(*two, "Bewakoof", "CUSTOMER_REFUSED"), Chat(*two, "boAt", "CUSTOMER_REFUSED")
    for c in (a, b):
        c.say("I don't want it, return it"); c.say("yes")
    assert a.writes() == {} and b.writes() == {"rto": 1}


@pytest.mark.parametrize("lang,text", [("en", "I have no cash"), ("hinglish", "cash nahi hai abhi"), ("hi", "अभी कैश नहीं है"), ("ta", "இப்போது பணம் இல்லை")])
def test_a_brand_without_online_payment_never_offers_it(api, fake, lang, text):
    put(api, "Bewakoof", {**FRIENDLY, "allowed_actions": ["reattempt"], "signoff": ""})
    c = Chat(api, fake, "Bewakoof", "COD_NOT_READY", lang)
    c.say(text)
    assert not re.search("online|ऑनलाइन|ஆன்லைன்", c.opener + c.text) and c.state == "COLLECTING_SLOT"


@pytest.mark.parametrize("supported,expected", [(["en", "hi"], "en"), (["hi"], "hi"), (["ta", "en"], "ta")])
def test_replies_only_in_the_brands_languages(api, fake, supported, expected):
    put(api, "Bewakoof", {**FRIENDLY, "supported_languages": supported, "signoff": ""})
    a, b = Chat(api, fake, "Bewakoof", lang="ta"), Chat(api, fake, "boAt", lang="ta")
    script = {"en": lambda t: not TAMIL.search(t) and not HINDI.search(t), "hi": HINDI.search, "ta": TAMIL.search}[expected]
    replies = [a.opener]
    for text in ("நாளை மாலை கொண்டு வாருங்கள்", "ஆமாம்"):  # still understood in the customer's language
        a.say(text); b.say(text); replies.append(a.text); assert TAMIL.search(b.text)
    assert all(script(t) for t in replies) and TAMIL.search(b.opener)
    assert a.state == b.state == "RESOLVED" and a.writes() == b.writes() == {"reattempt": 1}
    db = SessionLocal(); conv = db.get(Conversation, a.id.split(".")[0])
    assert conv.language == "ta"  # the customer's, for the desk and the statistics
    assert {m.language for m in db.scalars(select(Message).where(Message.conversation_id == conv.id, Message.direction == "outbound"))} == {expected}
    db.close()


def test_reminder_and_call_follow_the_brands_language_too(api, fake, monkeypatch):
    from app.core.config import get_settings
    from app.services.voice import request_call
    monkeypatch.setattr(get_settings(), "voice_provider", "simulated")  # places no call
    put(api, "Bewakoof", {**FORMAL, "supported_languages": ["en"]})
    c = Chat(api, fake, "Bewakoof", lang="hi")
    r = api.post(f"/api/eval/conversations/{c.id}/messages", json={"messages": []}).json()
    assert r["messages"][0]["text"].startswith("Dear Asha, just a reminder")
    db = SessionLocal(); conv = db.get(Conversation, c.id.split(".")[0])
    from app.models.entities import NdrEvent, Shipment
    call = asyncio.run(request_call(db, conv, db.get(Shipment, conv.shipment_id), db.get(NdrEvent, conv.ndr_event_id), language="hi", brand="Bewakoof", item="Kurta",
                                    now=datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc)))
    assert call.status == "simulated" and call.language == "en" and not HINDI.search(call.script)
    db.close()


@pytest.mark.parametrize("lang,word", [("en", "STOP"), ("hi", "मैसेज बंद करो"), ("ta", "STOP")])
def test_stop_works_for_every_setting_and_gets_no_signoff(two, lang, word):
    c = Chat(*two, "Bewakoof", lang=lang)
    c.say(word)
    assert c.state == "OPTED_OUT" and c.writes() == {"opt-out": 1} and "Regards" not in c.text and c.text
    assert c.say("hello?")["messages"] == []


def test_a_change_counts_from_the_next_message_and_blocks_a_pending_yes(two):
    api, fake = two
    c = Chat(api, fake, "boAt", "COD_NOT_READY")
    c.say("I want to pay online")
    assert c.state == "AWAITING_CONFIRMATION"
    put(api, "boAt", {**FRIENDLY, "allowed_actions": ["reattempt"], "tone": "formal"})
    c.say("yes")
    assert c.state == "HUMAN_HANDOFF" and c.writes() == {} and "We apologise, but I cannot make that change" in c.text


def test_a_new_brand_starts_with_safe_defaults_and_not_with_a_neighbours_settings(two):
    api, fake = two
    c = Chat(api, fake, "Brand New Co")
    b = next(x for x in api.get("/api/brands").json() if x["name"] == "Brand New Co")
    assert (b["tone"], b["greeting"], b["signoff"]) == ("friendly", "", "") and set(b["supported_languages"]) == set(tpl.LANGS)
    assert set(b["allowed_actions"]) == SUPPORTED_ACTIONS and c.opener.startswith("Hi Asha, this is Brand New Co")


@pytest.mark.parametrize("bad", [{"tone": "angry"}, {"tone": ""}, {"supported_languages": []}, {"supported_languages": ["fr", 7]}, {"supported_languages": "en"},
                                 {"greeting": "Get 20% off today!"}, {"signoff": "We will refund you"}])
def test_a_broken_setting_in_the_database_falls_back_and_the_customer_still_gets_an_answer(api, fake, bad):
    raw("Bewakoof", **bad)
    c = Chat(api, fake, "Bewakoof", lang="ta")
    assert c.opener.startswith("வணக்கம் Asha,") and not check_outgoing(c.opener)
    c.say("நாளை மாலை கொண்டு வாருங்கள்"); c.say("ஆமாம்")
    assert c.state == "RESOLVED" and c.writes() == {"reattempt": 1}


@pytest.mark.parametrize("actions", [[], "reattempt", {"rto": True}, ["refund", None]])
def test_unreadable_actions_mean_that_nothing_is_written(api, fake, actions):
    raw("Bewakoof", allowed_actions=actions)
    c = Chat(api, fake, "Bewakoof")
    for text in ("tomorrow evening please", "yes"):
        c.say(text)
        assert c.state == "HUMAN_HANDOFF" and c.writes() == {}


def test_formal_wording_is_complete_safe_and_keeps_every_fact():
    for key, texts in tpl.T.items():
        for lang in tpl.LANGS:
            formal = tpl._template(key, lang, "formal")
            assert sorted(re.findall(r"\{\w+\}", formal)) == sorted(re.findall(r"\{\w+\}", texts[lang])), key
            assert not check_outgoing(formal) and tpl._template(key, lang, "friendly") == texts[lang]
            if lang == "en":
                assert not re.search(r"n't\b|'(?:ll|re|m)\b|^Hi\b|^Sorry\b", formal), (key, formal)
    assert all(tpl._template("reminder", lang, "formal") != tpl.T["reminder"][lang] for lang in tpl.LANGS)


def test_all_300_official_conversations_also_pass_with_a_formal_brand(monkeypatch):
    """The official labels and the harness are unchanged; only the brand is set differently."""
    real = B.settings_of
    monkeypatch.setattr("app.services.conversations.settings_of", lambda b: B.BrandSettings(name=real(b).name, tone="formal", greeting="Greetings.", signoff="Regards, Team"))
    summary, _ = asyncio.run(run_offline(today=date(2026, 12, 22)))
    assert (summary["passed"], summary["total"]) == (300, 300), summary["failures"][:3]


# ---------------------------------------------------------------- what is switched off is neither offered nor done, by any path
WORDS = {  # how a reply would offer the action, in any of the four languages
    "prepaid": "pay online|online pay|ऑनलाइन भुगतान|ஆன்லைன",
    "rto": r"return|wapas|वापस|திருப்பி அனுப்ப",
    "reattempt": "deliver again|another delivery|come again|try again|another attempt|still deliver|which day|pick a day|kaunsa din|dobara|kab bhejein|दोबारा|कौन सा दिन|மீண்டும்|எந்த நாள்",
    "address_update": "address|पता|முகவரி",
}
SUBSETS = [[a for i, a in enumerate(sorted(SUPPORTED_ACTIONS)) if n >> i & 1] for n in range(16)]
REASONS = ["CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", "ADDRESS_ISSUE", "COD_NOT_READY", "CUSTOMER_REFUSED"]
SAYS = {"en": ["what is the weather today", "give me a discount", "hmm", "no", "I have no cash", "yes"], "hinglish": ["aaj mausam kaisa hai", "discount do", "hmm", "nahi", "cash nahi hai", "haan"],
        "hi": ["आज मौसम कैसा है", "छूट दीजिए", "हम्म", "नहीं", "कैश नहीं है", "हाँ"], "ta": ["இன்று வானிலை எப்படி", "தள்ளுபடி கொடுங்கள்", "ம்ம்", "இல்லை", "பணம் இல்லை", "ஆமாம்"]}


@pytest.mark.parametrize("lang", tpl.LANGS)
@pytest.mark.parametrize("allowed", SUBSETS, ids=lambda a: "+".join(a) or "none")
def test_no_reply_offers_an_action_that_is_off(lang, allowed):
    """Every combination of actions, every reason and six kinds of answer: the opener and the reply name only what the brand allows."""
    from app.agents.agent import NdrAgent, ShipmentView

    def offers(text: str) -> set:
        # what the courier noted, or what we refuse, is no offer; neither is our own name for the case
        text = re.sub(r"couldn't find your address for|address nahi mila|पता नहीं मिला|முகவரி கிடைக்கவில்லை", "", text)
        return {a for a, words in WORDS.items() if re.search(words, text, re.I)}
    for reason in REASONS:
        view = ShipmentView(awb="A1", first_name="Asha", brand="Testmart", item="Kurta", cod_amount=499, city="Pune", reason_code=reason, allowed_actions=allowed)
        agent = NdrAgent(view, executor=None, ops_contact="the desk", today=date(2026, 12, 22))
        assert offers(agent.opener(lang)[0]) <= set(allowed), (reason, agent.opener(lang)[0])
        for text in SAYS[lang]:
            res, _, _ = asyncio.run(agent.on_message(text, "WAITING_FOR_CUSTOMER", {}, lang))
            reply = " ".join(res.replies)
            assert reply and offers(reply) <= set(allowed), (reason, text, reply)
            assert allowed or res.state == "HUMAN_HANDOFF"  # nothing to offer: the desk has it


def test_the_desk_cannot_carry_out_what_the_brand_switched_off(two):
    a, b = Chat(*two, "Bewakoof"), Chat(*two, "boAt")
    for c, code in ((a, 422), (b, 200)):
        r = c.api.post(f"/api/conversations/{c.id.split('.')[0]}/actions", headers=OPS, json={"action": "prepaid", "payload": {}})
        assert r.status_code == code, r.text
    assert a.writes() == {} and b.writes() == {"payment-mode": 1}
    put(two[0], "Bewakoof", {**FORMAL, "allowed_actions": [*FORMAL["allowed_actions"], "prepaid"]})
    assert a.api.post(f"/api/conversations/{a.id.split('.')[0]}/actions", headers=OPS, json={"action": "prepaid", "payload": {}}).status_code == 200


def test_the_recovery_job_respects_a_switched_off_action_and_the_brands_language(api, fake):
    from app.services import jobs
    everything = {**FRIENDLY, "signoff": ""}
    put(api, "Bewakoof", everything); put(api, "boAt", {**everything, "supported_languages": ["en"]})
    a, b = Chat(api, fake, "Bewakoof", "COD_NOT_READY", "ta"), Chat(api, fake, "boAt", "COD_NOT_READY", "ta")
    for c in (a, b):
        c.say("ஆன்லைனில் பணம் செலுத்துகிறேன்"); assert c.state == "AWAITING_CONFIRMATION"
        fake.forced = [500] * 20
        c.say("ஆமாம்"); fake.forced = []
        assert c.state == "HUMAN_HANDOFF" and c.writes() == {}
    put(api, "Bewakoof", {**everything, "allowed_actions": ["reattempt"]})  # while the write is still waiting for the TMS
    asyncio.run(jobs.recover_pending_writes()); asyncio.run(jobs.recover_pending_writes())
    assert a.writes() == {} and b.writes() == {"payment-mode": 1}
    db = SessionLocal()
    last = db.scalars(select(Message).where(Message.conversation_id == b.id.split(".")[0]).order_by(Message.id.desc())).first()
    assert last.direction == "outbound" and last.language == "en" and last.text.startswith("Done.") and not TAMIL.search(last.text)
    db.close()
