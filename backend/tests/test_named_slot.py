"""A yes may repeat the proposed day and time: "yes, tomorrow evening". It is consent only if they are exactly the ones on
the table; another day or time is a wish for that slot and is proposed anew. Driven through the whole agent."""
from datetime import date

import pytest

from app.agents.dates import _today_override, pin_today
from tests.test_conversation_flows import Chat

TUESDAY = date(2026, 12, 22)
SAME = [  # said to "tomorrow (Wednesday 23 Dec), in the evening"
    ("en", "yes, tomorrow evening"), ("en", "ok tomorrow is fine"), ("en", "Yes please, Wednesday evening. Thanks"), ("en", "sure, the evening slot"), ("en", "yes bring it tomorrow, I'll be home"),
    ("hinglish", "haan kal shaam ko aa jaiye"), ("hinglish", "theek hai, shaam wala slot kar do"), ("hinglish", "ji kal hi bhej dijiye, dhanyavaad"), ("hinglish", "haan budhwar ko bhej do"),
    ("hi", "जी, कल शाम को भेज दीजिए"), ("hi", "हाँ, कल ही ले आइए। मैं घर पर रहूँगी।"), ("hi", "ठीक है, शाम को आ जाइए"),
    ("ta", "ஆமா, நாளைக்கு வாங்க"), ("ta", "சரி, சாயங்காலம் கொண்டு வாங்க"), ("ta", "ஓகே, நாளைக்கே அனுப்புங்க. வீட்ல இருப்பேன்."),
]
OTHER = [
    ("en", "yes, tomorrow morning", ("2026-12-23", "morning")), ("en", "ok, friday evening", ("2026-12-25", "evening")), ("hinglish", "haan parso shaam ko", ("2026-12-24", "evening")),
    ("hinglish", "theek hai, subah wala kar do", ("2026-12-23", "morning")), ("hi", "हाँ, कल सुबह भेज दीजिए", ("2026-12-23", "morning")), ("ta", "சரி, காலைல வாங்க", ("2026-12-23", "morning")),
    ("ta", "ஆமா, வெள்ளிக்கிழமை வாங்க", ("2026-12-25", "evening")),
]
NO_YES = ["tomorrow evening?", "tomorrow evening", "yes tomorrow evening, but call first", "yes tomorrow evening if my wife is home", "not tomorrow evening", "yes, tomorrow evening to my office", "haan kal shaam ko nahi",
          "haan kal ya parso", "yes tomorrow or friday", "haan kal bhi aaye the", "haan kal tak bata dunga", "हाँ, कल शाम को नहीं", "हाँ कल पूछ कर बताऊँगा", "சரி, நாளைக்கு சொல்றேன்", "சரி, நாளைக்கு வேண்டாம்",
          "yes tomorrow evening, no wait", "yes, before tomorrow evening", "yes tomorrow evening after 9", "I said tomorrow evening yesterday", "who said tomorrow evening", "yes, every tomorrow with you people", "stop, not tomorrow"]


@pytest.fixture(autouse=True)
def tuesday():
    token = pin_today(TUESDAY)
    yield
    _today_override.reset(token)


def proposed(fake, language):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", language)
    c.say("tomorrow evening")
    assert c.conv.context["pending"]["date"] == "2026-12-23" and c.conv.context["pending"]["slot"] == "evening"
    return c


@pytest.mark.parametrize("language,text", SAME)
def test_the_proposed_slot_named_again_is_a_yes(fake, language, text):
    c = proposed(fake, language)
    c.say(text)
    assert c.total_writes() == 1
    assert c.writes("reattempt") == 1


@pytest.mark.parametrize("language,text,slot", OTHER)
def test_another_slot_is_proposed_not_booked(fake, language, text, slot):
    c = proposed(fake, language)
    c.say(text)
    assert c.total_writes() == 0
    assert (c.conv.context["pending"]["date"], c.conv.context["pending"]["slot"]) == slot
    c.say({"en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆமா"}[language])
    assert c.total_writes() == 1


@pytest.mark.parametrize("text", NO_YES)
def test_the_right_slot_without_a_clear_yes_books_nothing(fake, text):
    c = proposed(fake, "en")
    c.say(text)
    assert c.total_writes() == 0


@pytest.mark.parametrize("text", [t for _, t in SAME])
def test_a_named_slot_is_no_yes_to_a_return(fake, text):
    c = Chat(fake, "CUSTOMER_REFUSED", "en")
    c.say("I don't want it")
    assert c.conv.context["pending"]["type"] == "rto"
    c.say(text)
    assert c.writes("rto") == 0 and c.total_writes() == 0
