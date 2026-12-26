"""What the review of 26 December found: a STOP written to the desk, bare days, a visit and an address in one message, pincodes in
other digits, endless wrong pincodes, "no" after a booking, unanswered messages after a hand-back, common questions."""
import asyncio
from datetime import date

import pytest
from sqlalchemy import select

from app.agents import questions
from app.agents.dates import _today_override, pin_today
from app.agents.nlu_rules import classify, parse_address
from app.agents.safety import check_outgoing
from app.agents.templates import T
from app.database.session import SessionLocal
from app.models.entities import Conversation, Message, Shipment, TimelineEvent
from app.services import conversations as convs
from app.services.privacy import typed_address
from app.services.tenants import make_client
from tests.conftest import OPS
from tests.test_conversation_flows import Chat
from tests.test_staff_access import talk

TUESDAY = date(2026, 12, 22)
YES = {"en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆமா"}
ADDRESS = {"en": "Flat 12, Rose Villa, MG Road, near City Bank, 560038", "hinglish": "Flat 12, Rose Villa, MG Road, City Bank ke paas, 560038",
           "hi": "मकान 12, गांधी रोड, मंदिर के पास, 560038", "ta": "வீடு 12, காந்தி சாலை, கோவில் அருகில், 560038"}


@pytest.fixture(autouse=True)
def tuesday():
    token = pin_today(TUESDAY)
    yield
    _today_override.reset(token)


def hand_back(c):
    async def go():
        convs.resume_ai(c.db, c.conv)
        async with make_client("tms_fake_key") as client:
            return await convs.answer_waiting(c.db, c.conv, client)
    out = asyncio.run(go())
    c.db.refresh(c.conv)
    return out


def rows(c, model):
    return c.db.scalars(select(model).where(model.conversation_id == c.conv.id).order_by(model.id)).all()


# ------------------------------------------------------------------ STOP while the desk is answering
@pytest.mark.parametrize("text", ["STOP", "please stop messaging me", "message band karo", "मुझे मैसेज मत भेजो", "மெசேஜ் அனுப்பாதீங்க"])
def test_a_stop_written_to_the_desk_is_final(fake, text):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    convs.takeover(c.db, c.conv)
    assert len(c.say(text)) == 1  # the one confirmation
    assert c.conv.state == "OPTED_OUT" and c.writes("opt-out") == 1
    with pytest.raises(Exception, match="opted out"):
        convs.operator_message(c.db, c.conv, "Hello, one more thing")
    assert c.say("hello?") == [] and hand_back(c) == []


def test_the_desk_cannot_write_after_a_stop_in_a_takeover(api, fake):
    awb, cid, raw = talk(api, fake)
    api.post(f"/api/conversations/{cid}/takeover", headers=OPS)
    api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "STOP"})
    r = api.post(f"/api/conversations/{cid}/operator-message", headers=OPS, json={"text": "Hi, the desk here."})
    assert r.status_code == 422
    db = SessionLocal()
    assert db.get(Conversation, cid).state == "OPTED_OUT"
    db.close()


# ------------------------------------------------------------------ a bare day
BARE = [("tomorrow", "2026-12-23"), ("Tomorrow please.", "2026-12-23"), ("on Monday", "2026-12-28"), ("24 Dec", "2026-12-24"), ("kal", "2026-12-23"), ("kal hi", "2026-12-23"), ("parso", "2026-12-24"),
        ("कल", "2026-12-23"), ("शुक्रवार को", "2026-12-25"), ("நாளை", "2026-12-23"), ("நாளைக்கு", "2026-12-23"), ("வெள்ளிக்கிழமை", "2026-12-25"), ("திங்கட்கிழமை", "2026-12-28")]


@pytest.mark.parametrize("text,day", BARE)
def test_a_bare_day_answers_which_day(text, day):
    u = classify(text, today=TUESDAY)
    assert (u.intent, u.date) == ("reattempt", day)


@pytest.mark.parametrize("language,text", [("en", "tomorrow"), ("hinglish", "kal"), ("hi", "कल"), ("ta", "நாளை")])
def test_a_bare_day_leads_to_the_slot_and_writes_nothing_by_itself(fake, language, text):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", language)
    c.say(text)
    assert c.conv.state == "COLLECTING_SLOT" and c.conv.context["sched"]["date"] == "2026-12-23" and c.total_writes() == 0


@pytest.mark.parametrize("text", ["kal aaye the", "who comes tomorrow", "not tomorrow", "I came yesterday", "maybe tomorrow", "कल आए थे", "நேற்று வந்தாங்க"])
def test_a_day_in_another_sentence_is_no_wish(text):
    assert classify(text, today=TUESDAY).intent != "reattempt"


def test_a_bare_day_is_no_yes_to_the_payment_link(fake):
    c = Chat(fake, "COD_NOT_READY", "en")
    c.say("I will pay online")
    c.say("tomorrow")
    assert c.total_writes() == 0


# ------------------------------------------------------------------ a visit and an address in one message
BOTH = [("en", "Please deliver tomorrow evening, my new address is " + ADDRESS["en"]), ("hinglish", "kal shaam ko bhejna, naya address hai " + ADDRESS["hinglish"]),
        ("hi", "कल शाम को भेजिए, नया पता है " + ADDRESS["hi"]), ("ta", "நாளை மாலை அனுப்புங்கள், புதிய முகவரி " + ADDRESS["ta"]), ("en", ADDRESS["en"] + ", deliver tomorrow evening"),
        ("en", ADDRESS["en"] + " and please come tomorrow evening")]


@pytest.mark.parametrize("language,text", BOTH)
def test_address_first_then_the_visit_each_with_its_own_yes(fake, language, text):
    c = Chat(fake, "ADDRESS_ISSUE", language)
    c.say(text)
    line = c.conv.context["pending"]["address"]["line1"] if "address" in c.conv.context["pending"] else c.conv.context["pending"]["line1"]
    assert line.startswith(("Flat 12", "मकान 12", "வீடு 12")) and c.total_writes() == 0
    c.say(YES[language])
    assert c.writes("address") == 1 and c.writes("reattempt") == 0
    pending = c.conv.context["pending"]
    assert (pending["type"], pending["date"], pending["slot"]) == ("reattempt", "2026-12-23", "evening")
    c.say(YES[language])
    assert c.writes("reattempt") == 1 and c.shipment["next_attempt"] == {"date": "2026-12-23", "slot": "evening"}


@pytest.mark.parametrize("text,line", [
    ("Flat 5, Monday Market Road, near Evening Star School, 560038", "Flat 5, Monday Market Road"),
    ("House 7, Morning Glory Society, MG Road, near bank, 560038", "House 7, Morning Glory Society, MG Road"),
    ("My old address is Flat 5, Palm Grove, new address is Flat 12, Rose Villa, near bank, 560038", "Flat 12, Rose Villa"),
    ("नया पता है मकान 12, गांधी रोड, पुरानी सब्ज़ी मंडी के पास, 560038", "मकान 12, गांधी रोड"),
    ("New address is Flat 12, Rose Villa, near the old market, 560038, old address was Flat 5, Palm Grove", "Flat 12, Rose Villa"),
    ("address galat hai, Flat 12, Rose Villa, near bank, 560038", "Flat 12, Rose Villa"),
    ("I have shifted, my new address is Flat 12, Rose Villa, near bank, 560038", "Flat 12, Rose Villa")])
def test_only_the_address_is_the_address(text, line):
    assert parse_address(text).line1 == line


def test_an_old_market_is_a_landmark_not_an_old_address():
    assert parse_address("मेरा नया पता है मकान 12, गांधी रोड, पुरानी सब्ज़ी मंडी के पास, 560038").landmark == "पुरानी सब्ज़ी मंडी"
    assert "old market" in parse_address("New address is Flat 12, Rose Villa, near the old market, 560038").landmark


@pytest.mark.parametrize("text", ["My old address is Flat 5, Palm Grove, new address is Flat 12, Rose Villa, near bank, 560038", "I moved from Flat 5, Palm Grove, my new address is Flat 12, Rose Villa, near bank, 560038"])
def test_an_old_address_is_masked_too(text):
    from app.core.pii import redact_text
    shown = redact_text(text, [], sorted(typed_address(text)))
    assert "Palm Grove" not in shown and "Rose Villa" not in shown


# ------------------------------------------------------------------ pincodes
@pytest.mark.parametrize("text", ["५६००३८", "௫௬௦௦௩௮", "560 038", "560-038", "pincode 560 038", "पिनकोड ५६० ०३८", "Flat 12, Rose Villa, near bank, pincode 560 038", "மகான் 12, கோவில் அருகில், ௫௬௦௦௩௮"])
def test_a_pincode_in_other_digits_or_with_a_gap(text):
    u = classify(text, today=TUESDAY)
    assert "560038" in (u.bare_pincode, u.address.pincode)
    from app.core.pii import redact_text
    assert not any(p in redact_text(text, [], []) for p in ("560 038", "560-038", "५६० ०३८"))


@pytest.mark.parametrize("text", ["98765 43210", "call 9876 543 210", "12 345 678", "987 654 321"])
def test_part_of_a_phone_number_is_no_pincode(text):
    u = classify(text, today=TUESDAY)
    assert len(u.bare_pincode or "") != 6 and not u.address.pincode


@pytest.mark.parametrize("language", list(ADDRESS))
def test_three_wrong_pincodes_reach_the_desk(fake, language):
    c = Chat(fake, "ADDRESS_ISSUE", language)
    c.say(ADDRESS[language].replace("560038", "12345"))
    c.say("12346")
    assert c.conv.state == "VALIDATING_PINCODE"
    c.say("12347")
    assert c.conv.state == "HUMAN_HANDOFF" and c.conv.handoff_reason == "pincode_not_valid" and c.total_writes() == 0


# ------------------------------------------------------------------ "no" after a booking, and the unclear counter
@pytest.mark.parametrize("language,no", [("en", "No, don't"), ("hinglish", "nahi"), ("hi", "नहीं"), ("ta", "இல்லை")])
def test_no_after_the_booking_says_that_it_stands(fake, language, no):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", language)
    c.say("tomorrow evening" if language == "en" else {"hinglish": "kal shaam ko bhej do", "hi": "कल शाम को भेज दीजिए", "ta": "நாளைக்கு சாயங்காலம் கொண்டு வாங்க"}[language])
    c.say(YES[language])
    reply = c.say(no)[0]
    assert T["stands_reattempt"][language].split(".")[0].split("।")[0] in reply and "23" in reply
    assert c.total_writes() == 1 and c.shipment["next_attempt"]["date"] == "2026-12-23"


def test_unclear_messages_count_only_in_a_row(fake):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.say("asdf qwer"); c.say("blah"); c.say("tomorrow morning"); c.say("no"); c.say("zxcv")
    assert c.conv.state != "HUMAN_HANDOFF"
    c.say("qqq www"); c.say("eee rrr")
    assert c.conv.state == "HUMAN_HANDOFF"


# ------------------------------------------------------------------ after the hand-back
@pytest.mark.parametrize("text", list(YES.values()) + ["Yes, confirmed", "ok go ahead"])
def test_a_yes_written_during_the_takeover_is_never_consent(fake, text):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.say("tomorrow evening")
    assert c.conv.context["pending"]
    convs.takeover(c.db, c.conv)
    c.say(text)
    replies = hand_back(c)
    assert len(replies) == 1 and c.total_writes() == 0 and c.conv.state != "RESOLVED"


@pytest.mark.parametrize("language,text", [("en", "tomorrow morning"), ("hinglish", "kal subah bhej do"), ("hi", "कल सुबह भेज दीजिए"), ("ta", "நாளைக்கு காலைல வாங்க")])
def test_the_waiting_message_gets_one_answer(fake, language, text):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", language)
    convs.takeover(c.db, c.conv)
    c.say("hello"); c.say(text); c.say(YES[language])
    replies = hand_back(c)
    assert len(replies) == 1 and c.conv.state == "AWAITING_CONFIRMATION" and c.total_writes() == 0
    assert hand_back(c) == []  # not twice
    assert rows(c, TimelineEvent)[-2].ai_decision.startswith("after the hand-back:") or any((e.ai_decision or "").startswith("after the hand-back:") for e in rows(c, TimelineEvent))


def test_a_message_the_desk_answered_is_not_answered_again(fake):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    convs.takeover(c.db, c.conv)
    c.say("tomorrow morning")
    convs.operator_message(c.db, c.conv, "Hi, the desk here. We are looking into it.")
    before = len(rows(c, Message))
    assert hand_back(c) == [] and len(rows(c, Message)) == before


def test_the_hand_back_endpoint_answers(api, fake):
    awb, cid, raw = talk(api, fake, "CUSTOMER_NOT_REACHABLE")
    api.post(f"/api/conversations/{cid}/takeover", headers=OPS)
    api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "tomorrow morning"})
    back = api.post(f"/api/conversations/{cid}/resume", headers=OPS).json()
    assert back["mode"] == "ai" and back["state"] == "AWAITING_CONFIRMATION" and len(back["replies"]) == 1


# ------------------------------------------------------------------ common questions
ASKED = {
    "where": ["Where is my parcel?", "mera parcel kahan hai", "मेरा पार्सल कहाँ है?", "என் பார்சல் எங்கே?"],
    "received": ["I already received it", "mujhe mil gaya", "मुझे मिल गया", "எனக்கு கிடைச்சிடுச்சு"],
    "never_came": ["The courier never came", "courier wala aaya hi nahi", "कूरियर वाला आया ही नहीं", "யாரும் வரவில்லை"],
    "amount": ["How much do I have to pay?", "kitna paisa dena hai", "कितने पैसे देने हैं?", "எவ்வளவு பணம் கொடுக்கணும்?"],
    "someone_else": ["Leave it with the security guard", "guard ko de do", "गार्ड को दे दीजिए", "செக்யூரிட்டிகிட்ட கொடுத்துடுங்க"],
}
CASES = [(name, lang, text) for name, texts in ASKED.items() for lang, text in zip(("en", "hinglish", "hi", "ta"), texts)]


@pytest.mark.parametrize("name,language,text", CASES)
def test_a_common_question_gets_an_answer_and_writes_nothing(fake, name, language, text):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", language)
    reply = c.say(text)[0]
    assert questions.asked(text) == name and c.total_writes() == 0
    assert T["clarify"][language].split("{")[0].strip() not in reply and check_outgoing(reply) == []
    assert c.conv.state == ("HUMAN_HANDOFF" if name == "received" else "WAITING_FOR_CUSTOMER")
    if name == "amount":
        assert str(int(c.shipment["cod_amount"])) in reply.replace(",", "")
    if name in ("where", "never_came"):  # no invented time of arrival
        assert not any(w in reply.lower() for w in ("minutes", "hours", "on the way", "raste mein", "रास्ते में"))


def test_a_question_keeps_the_open_proposal_and_does_not_confirm_it(fake):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.say("tomorrow evening")
    reply = c.say("How much do I have to pay?")[0]
    assert "Is that correct?" in reply and c.total_writes() == 0 and c.conv.state == "AWAITING_CONFIRMATION"
    c.say("yes")
    assert c.writes("reattempt") == 1


@pytest.mark.parametrize("text", ["I have not received it", "abhi tak nahi mila", "payment link mil gaya", "got it", "Got it, thanks", "ok got it", "I got the address", "Have you already delivered it?", "how much time will it take"])
def test_not_everything_with_these_words_means_received(text):
    assert questions.asked(text) != "received"


def test_a_return_said_with_a_question_is_still_a_return(fake):
    c = Chat(fake, "CUSTOMER_REFUSED", "en")
    c.say("Nobody came. Cancel the order")
    assert c.conv.context["pending"]["type"] == "rto" and c.total_writes() == 0


@pytest.mark.parametrize("lang, ask, again", [("en", "I will pay online", "I will pay online"), ("hinglish", "Main online pay karunga", "Main online pay karunga"),
                                              ("hi", "मैं ऑनलाइन पेमेंट करूँगा", "मैं ऑनलाइन पेमेंट करूँगा"), ("ta", "நான் ஆன்லைனில் பணம் செலுத்துகிறேன்", "நான் ஆன்லைனில் பணம் செலுத்துகிறேன்")])
def test_asking_twice_to_pay_online_sends_one_link_and_reads_well(fake, lang, ask, again):
    c = Chat(fake, "COD_NOT_READY", lang if lang != "hinglish" else "en")
    c.say(ask, YES[lang])
    assert c.writes("payment-mode") == 1
    reply = " ".join(c.say(again))
    assert c.writes("payment-mode") == 1
    assert reply and not any(x in reply for x in ("..", "।।", "।.", ".।")), reply


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
def test_the_reply_for_something_already_done_has_single_full_stops(fake, lang):
    c = Chat(fake, "COD_NOT_READY", lang if lang != "hinglish" else "en")
    c.shipment["payment_mode"] = "PREPAID_PENDING"  # switched before this conversation
    c.db.get(Shipment, c.conv.shipment_id).payment_mode = "PREPAID_PENDING"
    c.db.commit()
    reply = " ".join(c.say({"en": "I will pay online", "hinglish": "Main online pay karunga", "hi": "मैं ऑनलाइन पेमेंट करूँगा", "ta": "நான் ஆன்லைனில் பணம் செலுத்துகிறேன்"}[lang]))
    assert c.conv.state == "RESOLVED" and c.writes("payment-mode") == 0 and not any(x in reply for x in ("..", "।।", "।.", ".।")), reply
