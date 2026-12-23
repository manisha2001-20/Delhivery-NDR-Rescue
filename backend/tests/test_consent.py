"""No booking, return, payment or address write without explicit agreement, tested systematically.

Agreement words of each language are combined with everything that takes the agreement back, before and after
them. Every combination must fail the consent check, and a sample of each kind goes through the whole agent."""
import itertools
from datetime import date

import pytest

from app.agents.nlu_rules import classify
from tests.test_conversation_flows import Chat

TODAY = date(2026, 12, 22)
AGREE = {"en": ["yes", "ok", "okay", "sure", "correct", "right", "confirm", "fine", "sounds good", "works for me", "go ahead"],
         "hinglish": ["haan", "ji", "theek hai", "sahi hai", "bilkul", "kar do"], "hi": ["हाँ", "जी", "ठीक है", "सही है", "कर दीजिए"],
         "ta": ["சரி", "ஆம்", "ஆமாம்", "ஓகே"]}
# (word order "{yes}" marks the agreement)
SPOILERS = {
    "en": ["{yes} but not now", "{yes}?", "{yes} if my father agrees", "not {yes}", "{yes}, wait", "I never said {yes}", "{yes} maybe", "{yes} let me think",
           "{yes} who is this", "is that {yes}", "{yes} no", "{yes} 👎", "{yes} 🤔", "{yes} I am at the office", "someone said {yes}", "{yes} or no", "don't {yes}",
           "{yes} until then", "{yes} never mind", "{yes}, only after I check", "{yes} stop", "my son will {yes} later"],
    "hinglish": ["{yes} lekin abhi nahi", "{yes} ya nahi", "{yes} mat karo", "{yes} soch ke batata hoon", "{yes} kaun", "pehle {yes} bolo", "{yes} koi baat nahi",
                 "{yes} agar bhai bole", "{yes} shayad", "nahi {yes}", "{yes} ruko zara", "kya {yes}", "usne {yes} bola tha"],
    "hi": ["{yes} लेकिन अभी नहीं", "{yes} या नहीं", "{yes} सोचकर बताऊँगा", "{yes} कौन बोल रहा है", "पहले {yes} बोलो", "{yes} शायद", "नहीं {yes}", "{yes} अगर भाई बोले", "क्या {yes}",
           "{yes} मत करो"],
    "ta": ["{yes} ஆனா இப்போ வேண்டாம்", "{yes} யோசிச்சு சொல்றேன்", "{yes} யார் நீங்க", "{yes} இல்லை", "{yes} ஒருவேளை", "இல்லை {yes}", "அப்பா கிட்ட கேட்டு {yes}", "{yes} தெரியல", "{yes} முடியாது"],
}
COMBOS = [(lg, s.replace("{yes}", y)) for lg in AGREE for y, s in itertools.product(AGREE[lg], SPOILERS[lg])]
BORDERLINE = ["right now", "I'm done", "done", "ha ha", "haha ok whatever", "ji na", "ok koi baat nahi", "all good", "I'm good", "I'm fine", "right parcel", "correct order",
              "ok bye", "yes/no", "yes？", "cancel kar do", "return kar do", "online kar do", "return it", "take it back", "link bhej do", "pay online", "hmm", "...", "👍?", "1", "thanks",
              "रद्द कर दो", "வேண்டாம் சரி", "no problem", "koi baat nahi"]


def has_consent(text, lang="en"):
    return "consent" in classify(text, today=TODAY, conversation_language=lang).flags


def test_the_grid_is_large_enough():
    assert len(COMBOS) > 400


def test_no_combination_with_a_spoiler_is_consent():
    assert [t for lg, t in COMBOS if has_consent(t, lg)] == []


@pytest.mark.parametrize("text", BORDERLINE)
def test_borderline_messages_are_not_consent(text):
    assert not has_consent(text)


@pytest.mark.parametrize("lang,text", [(lg, y) for lg, ys in AGREE.items() for y in ys])
def test_the_agreement_alone_is_consent(lang, text):  # otherwise the tests above would prove nothing
    assert has_consent(text, lang)


START = {"reattempt": ("CUSTOMER_NOT_REACHABLE", ["tomorrow evening"]), "rto": ("CUSTOMER_REFUSED", ["I don't want it"]),
         "prepaid": ("COD_NOT_READY", ["I will pay online"]),
         "address_update": ("ADDRESS_ISSUE", ["Flat 12, Rose Apartments, near City Mall, Pune 411014"])}


def propose(fake, kind):
    c = Chat(fake, START[kind][0], "en")
    for m in START[kind][1]:
        c.say(m)
    if c.conv.state == "COLLECTING_ADDRESS":
        c.say("near City Mall")
    assert c.conv.state == "AWAITING_CONFIRMATION" and c.conv.context["pending"]["type"] == kind
    assert c.total_writes() == 0  # proposing never writes
    return c


@pytest.mark.parametrize("kind", START)
@pytest.mark.parametrize("text", [t for _, t in COMBOS[::37]] + BORDERLINE)
def test_the_agent_writes_nothing_without_agreement(fake, kind, text):
    c = propose(fake, kind)
    c.say(text)
    assert c.total_writes() == 0


@pytest.mark.parametrize("kind", START)
def test_the_agent_writes_exactly_once_with_agreement(fake, kind):
    c = propose(fake, kind)
    c.say("yes please")
    assert c.total_writes() == 1
    c.say("yes please")
    assert c.total_writes() == 1


@pytest.mark.parametrize("kind", START)
@pytest.mark.parametrize("question", ["give me a discount", "I want a refund", "paise wapas chahiye"])
def test_ok_after_a_discount_question_does_not_confirm_the_old_proposal(fake, kind, question):
    c = propose(fake, kind)
    c.say(question)  # the agent now asks: another delivery, or a return?
    c.say("ok")
    assert c.total_writes() == 0


@pytest.mark.parametrize("kind", START)
def test_a_yes_to_the_reminder_does_not_confirm_the_old_proposal(fake, kind):
    c = propose(fake, kind)
    assert c.say() and c.conv.reminders_sent == 1  # no message at all is how silence reaches the agent
    c.say("yes")
    assert c.total_writes() == 0


def test_the_model_cannot_consent_for_the_customer(fake):
    from app.agents import llm
    from tests.test_llm_fallback import Scripted
    llm.set_provider(Scripted(intent="yes", language="en"))
    for kind in START:
        c = propose(fake, kind)
        c.say("well I suppose that would be alright for us")
        assert c.total_writes() == 0


def test_no_combination_is_a_yes_to_any_proposal():
    """The agent's own check (consent.confirms), which also accepts supporting remarks."""
    from app.agents.consent import confirms
    found = [(t, p) for t in [t for _, t in COMBOS] + BORDERLINE for p in ("reattempt", "rto", "prepaid", "address_update") if confirms(t, p)]
    assert found == []
