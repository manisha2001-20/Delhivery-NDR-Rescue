"""STOP with small words around it. The review of 26 December tried 43 wordings; 23 were not read as STOP ("Hi, STOP", "ok stop",
"stop calling me", "bhai stop karo"). 42 of them now end the contact, whoever is answering. One does not on purpose: "रुको" is "wait"."""
import asyncio
import time

import pytest
from sqlalchemy import select

from app.agents.consent import answer
from app.agents.nlu_rules import classify
from app.agents.opt_out import leaves
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.entities import Conversation, Message, VoiceCall
from app.services import conversations as convs, jobs
from tests.conftest import OPS
from tests.test_channels import inbound, signed, wa, wa_chat  # noqa: F401  (wa is a fixture)
from tests.test_conversation_flows import Chat
from tests.test_staff_access import talk, who

STOPS = ["STOP", "Hi, STOP", "hi stop", "hello STOP", "ok stop", "okay, stop", "please stop", "stop please", "pls stop", "stop it", "just stop", "STOP now", "Stop.", "no, stop", "yes stop",
         "stop calling me", "stop calling", "don't call me", "dont call me again", "do not call", "stop texting", "stop sending messages", "stop all messages", "sir stop", "bhai stop karo", "stop karo",
         "band karo", "bas karo", "call mat karo", "कॉल मत करो", "बंद करो", "STOP करो", "நிறுத்து", "நிறுத்துங்கள்", "ஸ்டாப்", "call pannadhinga", "கால் பண்ணாதீங்க", "stop stop", "STOP STOP STOP",
         "thanks, stop", "opt out", "remove my number"]
WAIT = "रुको"
MORE = ["Hello sir, please stop", "STOP 🙏", "enough, stop now", "Sorry, stop", "stop, I said", "don’t call me ever again", "call karna band karo", "भाई, बंद करो", "ठीक है, स्टॉप", "कृपया कॉल मत करना",
        "ஹலோ, STOP", "சரி, ஸ்டாப்", "இனி கால் பண்ணாதீங்க", "niruthunga", "रुको, STOP", "ruko stop", "wait, stop", "रुको, मैसेज मत भेजो", "मैसेज भेजना रोको", "message rok do",
        "கால் பண்ணாதீங்க, மெசேஜும் அனுப்பாதீங்க"]
NO_STOPS = [WAIT, "ruko", "ok ruko", "रुकिए", "रुक जाओ", "रोको", "डिलीवरी रोको", "parcel roko", "wait", "रुको, मैं देखता हूँ", "रुको, घर पर पूछ कर बताता हूँ", "ruko ruko, rakhna hai mujhe", "haan band karo", "stop, I will keep the parcel", "don't call me now", "don't call me today", "don't call me before 5", "call mat karo, message kar do", "Don't call me, just message",
            "कॉल मत करो, मैसेज करो", "கால் பண்ணாதீங்க, மெசேஜ் பண்ணுங்க", "போன் பண்ணாதீங்க மெசேஜ் அனுப்புங்க", "ok stop at the gate", "bus stop", "stop the return", "please stop the delivery", "don't stop", "stop tomorrow", "nonstop",
            "ok", "yes", "no", "thanks", "hi", "now", "band hai", "call karo", "call me", "please call"]


def test_the_list_is_the_one_of_the_review():
    assert len(set(STOPS)) == 42 and WAIT not in STOPS


@pytest.mark.parametrize("text", STOPS + MORE)
def test_it_is_a_stop_whatever_was_proposed(text):
    u = classify(text)
    assert [u.intent, *(answer(text, u, p) for p in ("reattempt", "rto", "prepaid", "address_update"))] == ["opt_out"] * 5


@pytest.mark.parametrize("text", NO_STOPS)
def test_a_look_alike_silences_nobody(text):
    assert classify(text).intent != "opt_out"


@pytest.mark.parametrize("before", ["ai", "proposal", "desk", "proposal, then desk"])
@pytest.mark.parametrize("text", STOPS)
def test_one_goodbye_and_nothing_else(fake, text, before):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    if "proposal" in before:
        c.say("tomorrow evening")
        assert c.conv.context["pending"]
    if "desk" in before:
        convs.takeover(c.db, c.conv)
    assert len(c.say(text)) == 1
    assert c.conv.state == "OPTED_OUT" and c.shipment["opted_out"] is True
    assert c.writes("opt-out") == c.total_writes() == 1
    assert c.say("hello?", "yes", "tomorrow morning") == [] and c.say() == []
    with pytest.raises(convs.PolicyViolation):
        convs.operator_message(c.db, c.conv, "Hello again")
    assert c.total_writes() == 1


@pytest.mark.parametrize("before", ["ai", "proposal", "desk"])
def test_wait_is_no_stop_and_no_yes(fake, before):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "hi")
    if before == "proposal":
        c.say("कल शाम को भेज दीजिए")
    if before == "desk":
        convs.takeover(c.db, c.conv)
    c.say(WAIT)
    assert c.conv.state != "OPTED_OUT" and c.total_writes() == 0


@pytest.mark.parametrize("role", ["shared token", "agent", "supervisor", "admin"])
@pytest.mark.parametrize("taken", [False, True], ids=["AI answers", "desk answers"])
def test_every_way_to_reach_the_customer_is_closed(api, fake, monkeypatch, taken, role):
    monkeypatch.setattr(get_settings(), "voice_provider", "simulated")
    monkeypatch.setattr(get_settings(), "voice_quiet_start_hour", 24)
    monkeypatch.setattr(get_settings(), "voice_quiet_end_hour", 0)
    h = OPS if role == "shared token" else who(api, role)
    awb, cid, _ = talk(api, fake, "CUSTOMER_NOT_REACHABLE")
    post = lambda path, body=None: api.post(f"/api/conversations/{cid}/{path}", headers=h, json=body)  # noqa: E731
    if taken:
        assert post("takeover").status_code == 200
    assert post("simulate/customer", {"text": "Hi, STOP"}).status_code == 200

    def sent():
        db = SessionLocal()
        try:
            return db.scalars(select(Message.id).where(Message.conversation_id == cid, Message.direction == "outbound")).all()
        finally:
            db.close()
    before = sent()
    assert post("operator-message", {"text": "Hello again"}).status_code == 422
    for action, payload in (("reattempt", {"date": "2026-12-24", "slot": "morning"}), ("prepaid", {}), ("rto", {}),
                            ("address_update", {"line1": "Flat 1, Rose Villa", "landmark": "bank", "city": "Pune", "pincode": "411045"})):
        assert post("actions", {"action": action, "payload": payload}).status_code in (403, 409, 422)
    call = post("voice-call").json()
    assert call["placed"] is False and call["status"] == "blocked" and "opted out" in call["error"]
    post("takeover")
    assert post("operator-message", {"text": "Hello again"}).status_code == 422
    assert post("resume").status_code == 409
    assert post("simulate/silence").json()["replies"] == []
    assert api.post(f"/api/shipments/{awb}/conversation", headers=h).status_code == 409
    assert api.post(f"/api/shipments/{awb}/simulation", headers=h).status_code in (403, 409)
    post("simulate/customer", {"text": "yes, tomorrow morning"})
    asyncio.run(jobs.follow_up_silent_customers())
    asyncio.run(jobs.retry_voice_calls())
    asyncio.run(jobs.recover_pending_writes())
    assert sent() == before
    assert {op: n for (a, op), n in fake.write_counts.items() if a == awb and n} == {"opt-out": 1}
    db = SessionLocal()
    assert {v.status for v in db.scalars(select(VoiceCall))} == {"blocked"} and db.get(Conversation, cid).state == "OPTED_OUT"
    db.close()


def test_a_desk_message_still_waiting_on_whatsapp_is_not_sent_after_a_stop(api, fake, wa):  # noqa: F811
    c = wa_chat(fake)
    signed(api, inbound("wamid.0", "hello"))
    convs.takeover(c.db, c.conv)
    convs.operator_message(c.db, c.conv, "This one is still in the queue")
    signed(api, inbound("wamid.1", "ok stop"))
    asyncio.run(jobs.flush_whatsapp())
    n = len(wa.sent)
    signed(api, inbound("wamid.2", "hello?"))
    asyncio.run(jobs.flush_whatsapp())
    assert len(wa.sent) == n and not any("still in the queue" in str(m) for m in wa.sent)


def test_a_long_message_of_small_words_is_read_quickly():
    start = time.perf_counter()
    for w in ("ok ", "stop ", "now ", "please stop it now ", "don't call me again ", "band karo "):
        leaves((w * 400)[:2000] + "x", "x")
    assert time.perf_counter() - start < 1
