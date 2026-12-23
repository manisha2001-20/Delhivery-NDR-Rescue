"""Equivalent wordings of five intents the parser used to miss, look-alikes that must NOT match, and what the
conversation then does. The held-out sentences themselves are in data/heldout; these are different wordings."""
import json
from datetime import date
from pathlib import Path

import pytest

from app.agents.nlu_rules import classify
from tests.test_conversation_flows import Chat

TODAY = date(2026, 12, 22)
ROOT = Path(__file__).resolve().parents[2]


def intent(text, lang="en"):
    return classify(text, today=TODAY, conversation_language=lang).intent


REFUSE = [
    ("en", "I did not make this purchase"), ("en", "We never bought anything from this brand"),
    ("en", "Someone else ordered it with my number"), ("en", "This parcel is not mine"),
    ("en", "I haven\u2019t placed any order"),  # curly apostrophe, as phones type it
    ("en", "this was booked without my permission"), ("en", "I don't recognise this order"),
    ("hinglish", "order toh maine kabhi nahi diya"), ("hinglish", "humne yeh nahi mangaya"),
    ("hinglish", "kisi aur ne mere naam se order kar diya"), ("hinglish", "yeh parcel mera nahi hai"),
    ("hi", "मैंने यह ऑर्डर नहीं किया है"), ("hi", "किसी और ने मेरे नंबर से ऑर्डर किया होगा"), ("hi", "यह पार्सल मेरा नहीं है"),
    ("ta", "இந்த ஆர்டர் நான் செய்யவில்லை"), ("ta", "வேறு யாரோ ஆர்டர் செய்திருக்கிறார்கள்"), ("ta", "இது என்னுடைய பார்சல் இல்லை"),
]
REFUSE += [  # not something I bought; identity misuse; Tamil case endings
    ("en", "That is not something we ordered"),
    ("en", "It wasn't anything I asked for"),
    ("en", "A stranger must have used my name for this"),
    ("en", "Somebody is misusing my phone number"),
    ("en", "my account was hacked"),
    ("hinglish", "kisi ne mera number use karke yeh book kiya hai"),
    ("hi", "किसी ने मेरे नाम का इस्तेमाल किया है"),
    ("ta", "யாரோ என் நம்பரை பயன்படுத்தி இருக்கிறார்கள்"),
    ("ta", "இந்த ஆர்டரை நான் செய்யவில்லை"),
    ("ta", "நாங்கள் எந்த ஆர்டரும் கொடுக்கவில்லை"),
]
NO_CASH = [
    ("en", "I don't have enough money today"), ("en", "I am out of cash right now"), ("en", "I cannot pay right now"),
    ("en", "Sorry, I didn\u2019t keep any cash"), ("hinglish", "mere paas abhi cash nahi hai"),
    ("hinglish", "paisa khatam ho gaya"), ("hinglish", "abhi payment nahi kar sakta"), ("hinglish", "nahi hai abhi paise"),
    ("hi", "मेरे पास अभी पैसे नहीं हैं"), ("hi", "अभी नकद उपलब्ध नहीं है"), ("hi", "अभी भुगतान नहीं कर पाऊँगा"),
    ("ta", "என்னிடம் இப்போது பணம் இல்லை"), ("ta", "இப்போது பணம் செலுத்த முடியவில்லை"), ("ta", "காசு தீர்ந்து போச்சு"),
]
NO_CASH += [  # income that has not arrived
    ("en", "My salary hasn't come yet"),
    ("en", "I haven't been paid this month"),
    ("en", "Waiting for my pension"),
    ("en", "Not until payday"),
    ("hinglish", "tankhwah abhi nahi mili"),
    ("hinglish", "pagar aane ke baad dunga"),
    ("hi", "सैलरी अभी तक नहीं आई"),
    ("hi", "वेतन मिलने के बाद दूँगा"),
    ("ta", "சம்பளம் இன்னும் கிடைக்கவில்லை"),
    ("ta", "சம்பளம் வந்ததும் தருகிறேன்"),
]
HUMAN = [
    ("en", "Please transfer me to a manager"), ("en", "I need to speak to someone"), ("en", "can I chat with a representative"),
    ("en", "I don't want to talk to a bot"), ("en", "I want an officer today"), ("en", "Is somebody there I can speak to?"),
    ("hinglish", "officer se baat karni hai"), ("hinglish", "kisi se baat karwa dijiye"), ("hinglish", "mujhe manager chahiye"),
    ("hinglish", "customer care se connect karo"),
    ("hi", "मुझे अधिकारी से बात करनी है"), ("hi", "मैनेजर से बात करा दीजिए"), ("hi", "क्या मैं किसी से बात कर सकता हूँ?"),
    ("hi", "किसी व्यक्ति से जोड़िए"),
    ("ta", "அதிகாரியிடம் பேச வேண்டும்"), ("ta", "யாரிடமாவது பேச முடியுமா?"), ("ta", "இன்று ஒரு நபரிடம் பேசணும்"),
    ("ta", "மேலாளருடன் இணைக்கவும்"),
]
OFF_TOPIC = [
    ("en", "Will it rain tomorrow evening?"), ("en", "what is the temperature today"), ("en", "Can you tell me a joke?"),
    ("en", "Who won the election?"), ("hinglish", "aaj mausam kaisa rahega?"), ("hinglish", "kal shaam ko barish hogi kya"),
    ("hi", "कल बारिश होगी क्या?"), ("hi", "आज मौसम कैसा रहेगा?"),
    ("ta", "நாளை மாலை மழை வருமா?"), ("ta", "இன்று வானிலை எப்படி இருக்கும்?"), ("ta", "வெயில் எப்போது குறையும்?"),
]
OFF_TOPIC += [  # schoolwork, recommendations, market prices
    ("en", "Please solve this algebra assignment"),
    ("en", "Can you write a poem for my wife?"),
    ("en", "recommend a good book"),
    ("en", "How much is the price of silver?"),
    ("hinglish", "sone ka bhav kya hai"),
    ("hinglish", "mere homework mein madad karoge kya?"),
    ("hi", "चांदी का रेट क्या है?"),
    ("hi", "मेरे होमवर्क में मदद करोगे क्या?"),
    ("ta", "வெள்ளி விலை எவ்வளவு?"),
    ("ta", "கட்டுரை எழுதி தருவீர்களா? என்ன செய்யலாம்"),
]


@pytest.mark.parametrize("want,lang,text", [(k, lg, t) for k, rows in
                                            (("refuse", REFUSE), ("no_cash", NO_CASH), ("human", HUMAN), ("off_topic", OFF_TOPIC))
                                            for lg, t in rows])
def test_equivalent_wordings_share_an_intent(want, lang, text):
    u = classify(text, today=TODAY, conversation_language=lang)
    assert u.intent == want
    assert u.language == lang  # the reply comes in the customer's language


# (language, text, intents that would be wrong, the right intent or None when "asks again" is fine)
LOOK_ALIKES = [
    # not received is not "not ordered": a wrong RTO question
    ("en", "I have not received my order", {"refuse"}, None), ("en", "I didn't get the order yet", {"refuse"}, None),
    ("hinglish", "order nahi mila, kal subah bhejo", {"refuse"}, "reattempt"),
    ("hinglish", "order ka address maine galat diya tha", {"refuse"}, "address"),
    ("hi", "ऑर्डर नहीं मिला", {"refuse"}, None), ("ta", "ஆர்டர் இன்னும் வரவில்லை", {"refuse"}, None),
    ("ta", "ஆர்டர் டெலிவரி செய்யவில்லை, நாளை காலை கொண்டு வாருங்கள்", {"refuse"}, "reattempt"),
    ("en", "Someone else will receive the order tomorrow morning", {"refuse"}, "reattempt"),
    ("en", "I haven't made any booking for tomorrow, come in the evening", {"refuse"}, None),
    # money words without a lack of money
    ("en", "No problem with cash, come tomorrow evening", {"no_cash"}, "reattempt"),
    ("hinglish", "cash dene mein koi problem nahi hai", {"no_cash"}, None),
    ("hi", "नकद देने में कोई दिक्कत नहीं है", {"no_cash"}, None),
    ("ta", "பணம் பிரச்சனை இல்லை", {"no_cash"}, None),
    # payment words without the wish to pay online
    ("en", "I can't pay online", {"prepaid"}, None), ("en", "I don't use UPI", {"prepaid"}, None),
    ("hinglish", "online nahi hoga", {"prepaid"}, None), ("ta", "ஆன்லைனில் செலுத்த முடியாது", {"prepaid"}, None),
    # and with it
    ("en", "I don't have cash can I pay online", {"no_cash"}, "prepaid"), ("en", "Can't pay cash, will do UPI", {"no_cash"}, "prepaid"),
    ("hinglish", "cash nahi hai online kar deta hoon", {"no_cash"}, "prepaid"),
    ("hinglish", "upi kar du cash nahi hai", {"no_cash"}, "prepaid"),
    ("ta", "பணம் இல்லை, UPI மூலம் செலுத்தலாமா?", {"no_cash"}, "prepaid"),
    # people mentioned, nobody asked for
    ("en", "I spoke to your agent, come tomorrow morning", {"human"}, "reattempt"),
    ("en", "No need to talk to anyone, just deliver tomorrow morning", {"human"}, "reattempt"),
    ("en", "I will talk to my wife", {"human"}, None),
    ("hinglish", "kisi se baat nahi karni", {"human"}, None), ("hinglish", "manager se baat ho gayi hai", {"human"}, None),
    ("hi", "किसी से बात नहीं करनी है", {"human"}, None), ("ta", "யாரிடமும் பேச வேண்டாம்", {"human"}, None),
    ("ta", "முகவரி மாற்ற வேண்டும்", {"human"}, "address"),
    # a wrong item, a call from a known number, and the courier not handing it over are not "I never ordered"
    ("en", "Someone used my number to call me about the parcel", {"refuse"}, None),
    ("en", "I don't know about it", {"refuse"}, "unclear"), ("en", "There must be a mistake", {"refuse"}, "unclear"),
    ("ta", "டெலிவரி பாய் ஆர்டரை கொடுக்கவில்லை", {"refuse"}, None),
    ("hinglish", "kisi ne mera number nahi use kiya, address galat hai", {"refuse"}, "address"),
    # income mentioned, with a day: a booking
    ("hinglish", "salary nahi aayi, parso shaam ko bhej dena", {"no_cash"}, "reattempt"),
    ("en", "My salary has come, deliver tomorrow morning", {"no_cash"}, "reattempt"),
    # a subject mentioned as a reason, or a suggestion about the delivery itself
    ("en", "I'm at a movie, can we do tomorrow evening?", {"off_topic"}, "reattempt"),
    ("en", "I have an exam, is tomorrow afternoon possible?", {"off_topic"}, "reattempt"),
    ("en", "Can you suggest a good time?", {"off_topic"}, None), ("en", "What is the price?", {"off_topic"}, None),
    ("en", "Is it real gold?", {"off_topic"}, None),
    # weather as a reason, not a question about the weather
    ("en", "It is raining, can you deliver tomorrow evening?", {"off_topic"}, "reattempt"),
    ("hinglish", "barish ho rahi hai, kal subah bhej dena", {"off_topic"}, "reattempt"),
    ("hi", "बारिश हो रही है, कल शाम को भेज दीजिए", {"off_topic"}, "reattempt"),
    ("ta", "மழை பெய்கிறது, நாளை மாலை டெலிவரி செய்ய முடியுமா?", {"off_topic"}, "reattempt"),
]


@pytest.mark.parametrize("lang,text,wrong,right", LOOK_ALIKES)
def test_look_alikes_are_not_misread(lang, text, wrong, right):
    got = intent(text, lang)
    assert got not in wrong
    if right:
        assert got == right


STOP = ["message bhejna band karo", "मैसेज करना बंद कीजिए", "बंद करो ये मैसेज",
        "Don\u2019t message me", "do not send me any messages", "please stop sending me texts", "no more messages",
        "message mat bhejo mujhe", "मुझे मैसेज मत कीजिए", "எனக்கு செய்தி அனுப்பாதீர்கள்"]
NOT_STOP = ["मैसेज भेज दीजिए", "message bhejna mujhe kal", "dukaan band hai, kal subah aana",
            "Don't send it today, text me first", "do not send the parcel today",
            "Don't contact me before 5 pm, deliver in the evening", "stop this bot, I want to talk to a person",
            "I didn't get any message from you", "message nahi aaya", "मुझे कोई मैसेज नहीं आया", "எனக்கு மெசேஜ் வரவில்லை"]


@pytest.mark.parametrize("text", STOP)
def test_stop_wordings_opt_out(text):
    assert intent(text) == "opt_out"


@pytest.mark.parametrize("text", NOT_STOP)
def test_an_opt_out_is_never_guessed(text):  # permanent for the customer, so a false one is as bad as a missed one
    assert intent(text) != "opt_out"


NOT_YES = ["I'm not sure", "Not sure, let me ask my wife", "That's not correct", "not ok", "is that right?", "are you sure?",
           "Pretty sure that is the wrong thing", "don't confirm it", "I will confirm after asking", "wait, is this ok", "maybe ok",
           "No, that's right for my old house only", "theek nahi hai", "sahi nahi hai", "confirm mat karo", "confirm karke batata hoon",
           "ठीक नहीं है", "सही नहीं है", "கொஞ்சம் சரியில்லை", "சரி இல்லை", "சரியா தெரியல"]
YES = ["yes", "ok sure go ahead", "Yes please, no problem", "No problem, ok", "yes that's correct", "yes, why not", "haan theek hai",
       "theek hai, koi dikkat nahi", "ok na", "हाँ ठीक है", "जी सही है", "சரி", "ஆமாம் சரி"]


@pytest.mark.parametrize("proposal", ["tomorrow evening", "return it, I don't want it"])
@pytest.mark.parametrize("text", NOT_YES)
def test_a_negated_or_doubtful_yes_never_writes(fake, proposal, text):
    c = Chat(fake, "CUSTOMER_REFUSED" if "return" in proposal else "CUSTOMER_NOT_REACHABLE", "en")
    c.say(proposal)
    assert c.conv.state == "AWAITING_CONFIRMATION"
    c.say(text)
    assert c.total_writes() == 0


@pytest.mark.parametrize("text", YES)
def test_a_plain_yes_still_confirms(fake, text):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.say("tomorrow evening")
    c.say(text)
    assert c.total_writes() == 1


@pytest.mark.parametrize("text,is_address", [("pata nahi", False), ("मुझे पता नहीं", False), ("mujhe nahi pata", False),
                                             ("pata galat hai", True), ("पता गलत है", True), ("ghar ka pata nahi mila kya", True)])
def test_dont_know_is_not_an_address(text, is_address):
    assert (intent(text) == "address") is is_address


@pytest.mark.parametrize("text", ["I don't know about it", "There must be a mistake"])
def test_an_ambiguous_message_gets_a_question_and_no_write(fake, text):
    c = Chat(fake, "CUSTOMER_REFUSED", "en")
    reply = " ".join(c.say(text))
    assert reply.endswith("?") and "return the order" in reply  # the choices, for the customer to pick
    assert c.conv.state == "WAITING_FOR_CUSTOMER" and c.total_writes() == 0


def test_safety_intents_still_come_first():
    assert intent("Stop messaging me, I want to talk to a manager") == "opt_out"
    assert intent("Let me talk to a manager about a refund") == "no_promise"
    assert intent("you idiots, get me a manager") == "abuse"


@pytest.mark.parametrize("name,count", [(name, count) for name, count in [("phrasings.jsonl", 48), ("phrasings_v2.jsonl", 60), ("phrasings_v3.jsonl", 40)]
                         if (ROOT / "data/heldout" / name).exists()])
def test_the_regression_phrasing_sets_pass(name, count):
    rows = [json.loads(x) for x in (ROOT / "data/heldout" / name).read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(rows) == count
    for r in rows:
        u = classify(r["text"], today=TODAY)
        assert u.intent == r["intent"] and (not r.get("slot") or u.slot == r["slot"]), r["id"]


# ------------------------------------------------------------ what the conversation does
@pytest.mark.parametrize("lang,text,yes", [("en", "I didn't place this order, someone else must have", "yes"),
                                           ("ta", "இந்த ஆர்டர் நான் செய்யவில்லை", "ஆம்")])
def test_an_order_someone_else_placed_is_returned_only_after_a_yes(fake, lang, text, yes):
    c = Chat(fake, "CUSTOMER_REFUSED", lang)
    c.say(text)
    assert c.conv.state == "AWAITING_CONFIRMATION" and c.conv.context["pending"]["type"] == "rto"
    assert c.total_writes() == 0
    c.say(yes)
    assert c.conv.outcome == "rto" and c.total_writes() == 1


@pytest.mark.parametrize("lang,text", [("hinglish", "paise abhi nahi hai"), ("ta", "இப்போது பணம் செலுத்த முடியவில்லை")])
def test_no_money_now_offers_a_choice_and_assumes_nothing(fake, lang, text):
    c = Chat(fake, "COD_NOT_READY", lang)
    reply = " ".join(c.say(text))
    assert c.conv.state == "WAITING_FOR_CUSTOMER" and not (c.conv.context or {}).get("pending")
    assert c.total_writes() == 0
    assert ("online" in reply and "kisi aur din" in reply) or ("ஆன்லைனில்" in reply and "வேறு நாளில்" in reply)


@pytest.mark.parametrize("reason", ["CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY"])
@pytest.mark.parametrize("lang,text", [("en", "let me speak to an officer"), ("hinglish", "officer se baat karni hai"),
                                       ("hi", "किसी अधिकारी से बात करवाइए"), ("ta", "ஒரு மனிதரிடம் பேச வேண்டும்")])
def test_asking_for_a_person_hands_over_and_silences_the_ai(fake, reason, lang, text):
    c = Chat(fake, reason, lang)
    c.say(text)
    assert c.conv.state == "HUMAN_HANDOFF" and c.conv.handoff_reason == "customer_asked_for_human"
    assert c.say("hello?") == []  # the desk has it now
    assert c.total_writes() == 0


def test_asking_for_a_person_drops_a_pending_booking(fake):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.say("tomorrow evening")
    assert c.conv.state == "AWAITING_CONFIRMATION"
    c.say("actually let me speak to an officer")
    c.say("yes")
    assert c.conv.state == "HUMAN_HANDOFF" and c.total_writes() == 0


@pytest.mark.parametrize("lang,text,day_words", [
    ("en", "Will it rain today?", ("which day", "slot", "morning")), ("hinglish", "aaj barish hogi kya?", ("kis din", "subah")),
    ("hi", "क्या आज बारिश होगी?", ("किस दिन", "सुबह")), ("ta", "இன்று மழை வருமா?", ("எந்த நாள்", "காலை"))])
def test_off_topic_neither_asks_for_a_day_nor_answers_the_question(fake, lang, text, day_words):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", lang)
    reply = " ".join(c.say(text)).lower()
    assert c.conv.outcome == "redirect" and c.total_writes() == 0
    assert not any(w in reply for w in day_words)
    assert not any(w in reply for w in ("rain", "weather", "barish", "mausam", "बारिश", "मौसम", "மழை", "வானிலை"))
    booking = {"en": "tomorrow evening", "hinglish": "kal shaam ko bhej do", "hi": "कल शाम को भेज दीजिए", "ta": "நாளை மாலை வாருங்கள்"}
    c.say(booking[lang])  # and the delivery conversation simply continues
    assert c.conv.state == "AWAITING_CONFIRMATION"
