"""Chat spelling, consent, "don't cancel", choices that depend on the previous message, and wider wording of the
intents. None of the sentences comes from data/heldout."""
from datetime import date

import pytest

from app.agents.nlu_rules import classify
from app.agents.spelling import standardise
from tests.test_conversation_flows import Chat

TODAY = date(2026, 12, 22)


def read(text, lang="en"):
    return classify(text, today=TODAY, conversation_language=lang)


WORDINGS = {
    "refuse": [
        ("en", "This package belongs to somebody else"), ("en", "You are talking to the wrong customer"),
        ("en", "I no longer need this parcel"), ("en", "Please return the package"), ("en", "i didnt order ths parcel, not mine"),
        ("hinglish", "yeh parcel kisi aur ka hai"), ("hinglish", "maine kuch nhi mangwaya"), ("hinglish", "is ki zaroorat nhi hai ab"),
        ("hinglish", "cancle kr do"), ("hi", "यह पार्सल किसी और का है"), ("hi", "अब इसकी जरूरत नहीं"), ("hi", "इसे वापस कर दो"),
        ("ta", "நான் இதை வாங்கல"), ("ta", "நாங்க எதுவும் கேட்கவில்லை"), ("ta", "இந்த பார்சல் தேவையில்லை"), ("ta", "இது வேற ஒருத்தரோட பார்சல்"),
    ],
    "no_cash": [
        ("en", "My purse is empty"), ("en", "Money is really tight just now"), ("en", "i cant pay rite now"), ("en", "I'm broke this week"),
        ("hinglish", "mere pas pese nhi h"), ("hinglish", "jeb bilkul khali hai"), ("hinglish", "paise ki tangi chal rahi hai"),
        ("hi", "मेरी जेब बिल्कुल खाली है"), ("hi", "पैसों की तंगी है"), ("ta", "பணம் புரட்ட முடியல"), ("ta", "என்கிட்ட காசு இல்லங்க"),
    ],
    "human": [
        ("en", "Put me on to a supervisor"), ("en", "Forward my complaint to the manager"), ("en", "Can someone call me back?"),
        ("en", "I want to have a chat with your manager"), ("en", "refer me to a higher-up"), ("en", "conect me to a maneger"),
        ("hinglish", "manager se bat karwao"), ("hinglish", "kisise baat krwa do"), ("ta", "ஒரு ஆளிடம் பேசணும்"),
    ],
    "off_topic": [
        ("en", "how do I bake a cake"), ("en", "How can I learn guitar?"), ("hinglish", "chai kaise banti hai"), ("hinglish", "dosa banane ka tarika batao"),
        ("hi", "खीर कैसे बनाते हैं?"), ("ta", "இட்லி எப்படி சமைப்பது?"),
    ],
    "reattempt": [
        ("en", "come some other day"), ("en", "Can we reschedule?"), ("en", "delivr it tomorow evning"), ("en", "not today"),
        ("en", "Don't come today, come tomorrow morning"), ("hinglish", "kl shaam ko bhejdo"), ("hinglish", "kisi aur din aana"), ("hinglish", "aaj mat aana"),
        ("hi", "किसी और दिन आइए"), ("hi", "आज नहीं"), ("ta", "வேறு நாள் வாருங்கள்"), ("ta", "இன்று வேண்டாம்"),
    ],
    "keep_order": [
        ("en", "Please don't cancel my order"), ("en", "do not return it"), ("en", "I still want the parcel"), ("en", "dont cancel"),
        ("hinglish", "cancel mat karo"), ("hinglish", "wapas mat bhejo"), ("hinglish", "nahi, yeh parcel chahiye"),
        ("hi", "ऑर्डर रद्द मत कीजिए"), ("hi", "वापस मत भेजिए"), ("ta", "ரத்து செய்ய வேண்டாம்"), ("ta", "கேன்சல் பண்ணாதீங்க"),
    ],
    "opt_out": [("hinglish", "msg mt bhejo, message bnd kro"), ("en", "dont send me msgs"), ("ta", "எனக்கு மெசேஜ் போடாதீங்க")],
}


for _k, _rows in {  # found with the development set (phrasings_v4)
    "no_cash": [("en", "It's been a hard month money-wise"), ("en", "Things are financially difficult for us")],
    "human": [("en", "Give me your supervisor's contact number"), ("hinglish", "manager ka number dijiye"), ("hinglish", "kisi ko bolo mujhe call kare"),
              ("hi", "मैनेजर का नंबर दीजिए"), ("hi", "किसी से कहिए मुझे फोन करे"), ("ta", "மேனேஜர் நம்பர் கொடுங்க"), ("ta", "யாரையாவது எனக்கு போன் பண்ண சொல்லுங்க")],
    "prepaid": [("ta", "கூகுள் பே பண்ணலாமா?"), ("ta", "போன்பேல காசு அனுப்புறேன்")],
    "off_topic": [("en", "Translate thank you into Spanish"), ("en", "How do you say good night in Tamil?"), ("en", "What time is the last metro?"),
                  ("en", "When is the next bank holiday?"), ("hinglish", "pune ki bus kitne baje jaati hai"), ("hinglish", "kal chutti hai kya"),
                  ("hi", "दिल्ली की ट्रेन कब है?"), ("ta", "மதுரை ரயில் எப்போது?"), ("ta", "நாளை லீவு இருக்கா?")],
}.items():
    WORDINGS.setdefault(_k, []).extend(_rows)


@pytest.mark.parametrize("want,lang,text", [(k, lg, t) for k, rows in WORDINGS.items() for lg, t in rows])
def test_wordings(want, lang, text):
    u = read(text, lang)
    assert u.intent == want
    assert u.language == lang


@pytest.mark.parametrize("text,wrong,right", [
    ("Hand this parcel to the office staff tomorrow morning", {"human"}, "reattempt"),  # the parcel is handed over, not the customer
    ("This address belongs to someone else, mine is Flat 4, Lake Road, 411014", {"refuse"}, "address"),
    ("yeh number kisi aur ka hai", {"refuse"}, None), ("நான் பார்சல் வாங்கவில்லை", {"refuse"}, None),  # "I did not receive it"
    ("cancel kar do, nahi chahiye", {"keep_order"}, "refuse"), ("I don't want it, cancel it", {"keep_order"}, "refuse"),
    ("cancel nahi hua abhi tak", {"keep_order"}, None), ("I want it returned", {"keep_order"}, None),
    ("I don't need it today, bring it tomorrow morning", {"refuse"}, "reattempt"),
    ("How do I make the payment?", {"off_topic"}, None), ("return kaise karna hai", {"off_topic"}, None),
    ("account kaise banate hain", {"off_topic"}, None), ("my wallet is not empty, come tomorrow evening", {"no_cash"}, "reattempt"),
    ("My train is at 6, is tomorrow evening possible?", {"off_topic"}, "reattempt"), ("I'm on the bus, can we do tomorrow morning?", {"off_topic"}, "reattempt"),
    ("Is Monday a holiday for your courier?", {"off_topic"}, None), ("Translate your message into Hindi", {"off_topic"}, None),
    ("bus kab aayega parcel", {"off_topic"}, None), ("delivery boy ka number mera nahi hai", {"human"}, None),
    ("டெலிவரி முன் யாராவது கால் பண்ண சொல்லுங்க, நாளை காலை வாங்க", {"off_topic"}, None),
    ("ஜிபே இல்லை", {"prepaid"}, None), ("It is hard to find my house", {"no_cash"}, None),
    ("I can't wait another day", {"reattempt"}, None), ("aaj nahi tha ghar pe, kal subah aana", set(), "reattempt"),
    ("Can I manage it tomorrow morning", {"human"}, "reattempt"), ("wrong number", {"refuse"}, None),
])
def test_look_alikes(text, wrong, right):
    got = read(text).intent
    assert got not in wrong
    if right:
        assert got == right


def test_spelling_repairs_intent_words_but_never_creates_a_yes():
    assert standardise("plz cancl krdo, pese ni h") == "please cancel kar do, paise nahi hai"
    assert standardise("tommorow mornign") == "tomorrow morning"
    assert standardise("manage the cancer returns") == "manage the cancer returns"  # real words stay
    for typo in ("yess", "confrm", "corect", "okau", "surr"):
        assert standardise(typo) == typo
    u = read("Flat 12, Ni Apartments, Kl Road, near Pas Market, 411014")
    assert u.address.line1 and "Ni Apartments" in u.address.line1  # an address is stored exactly as typed


@pytest.mark.parametrize("text,slot", [
    ("Good morning", None), ("good evening sir", None), ("शुभ संध्या", None), ("காலை வணக்கம்", None), ("Good morning, please come tomorrow evening", "evening"),
    ("tomorrow morning", "morning"), ("Saturday is good, morning", "morning"), ("Tomorrow would be good morning time", "morning"), ("நாளை காலை வாங்க", "morning")])
def test_a_greeting_does_not_choose_a_slot(text, slot):
    assert read(text).slot == slot


def test_a_greeting_is_not_answered_with_got_it_morning(fake):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.say("Good morning")
    assert not c.conv.context.get("sched", {}).get("slot") and c.total_writes() == 0


# ------------------------------------------------------------ consent
NOT_CONSENT = [
    "yes but not at that address", "ok but my wife has to agree first", "okay if my brother is home", "I thought I said yes already to someone",
    "ok I'm thinking", "yes?", "confirm?", "sure about that?", "my brother said ok", "right now I am driving", "ok who is this", "the right one is blue",
    "haan bol raha hoon", "haan lekin abhi nahi", "theek hai soch ke bataunga", "ji kaun", "ok pehle bhai se puchunga", "haan haan pata hai",
    "हाँ लेकिन अभी नहीं", "ठीक है सोचकर बताऊँगा", "जी कौन?", "சரி ஆனா இப்போ வேண்டாம்", "சரி யோசிச்சு சொல்றேன்", "சரி யார் நீங்க",
    "never said ok", "yes I said I don't know", "not yet ok", "ya whatever", "k", "👍?", "yess maybe", "don't do it, ok",
]
CONSENT = ["yes", "Yes!", "ok thanks", "yes that is right", "yes, please go ahead", "sounds good", "works for me", "perfect, thank you", "haan ji",
           "haan kar do bhai", "theek hai ji", "ji bilkul", "हाँ जी", "ठीक है", "हाँ कर दो", "ஆமாங்க சரி", "சரி, நன்றி", "ok 👍"]
PROPOSALS = {"reattempt": ("CUSTOMER_NOT_REACHABLE", "tomorrow evening"), "rto": ("CUSTOMER_REFUSED", "I don't want it"),
             "prepaid": ("COD_NOT_READY", "I will pay online")}


def proposed(fake, kind):
    c = Chat(fake, PROPOSALS[kind][0], "en")
    c.say(PROPOSALS[kind][1])
    assert c.conv.state == "AWAITING_CONFIRMATION" and c.conv.context["pending"]["type"] == kind
    return c


@pytest.mark.parametrize("kind", PROPOSALS)
@pytest.mark.parametrize("text", NOT_CONSENT)
def test_nothing_short_of_agreement_writes(fake, kind, text):
    c = proposed(fake, kind)
    c.say(text)
    assert c.total_writes() == 0


@pytest.mark.parametrize("text", CONSENT)
def test_plain_agreement_writes_once(fake, text):
    c = proposed(fake, "reattempt")
    before = c.total_writes()
    c.say(text)
    assert c.total_writes() == before + 1
    c.say(text)  # a second yes books nothing more
    assert c.total_writes() == before + 1


@pytest.mark.parametrize("text,writes", [("Yes, please cancel it", 1), ("haan wapas bhej do", 1), ("cancel it", 0), ("yes cancel it but only if refund", 0)])
def test_a_return_needs_a_yes_not_just_the_word_cancel(fake, text, writes):
    c = proposed(fake, "rto")
    c.say(text)
    assert c.total_writes() == writes


@pytest.mark.parametrize("text", ["No, don't cancel it", "no I still want the parcel", "cancel mat karo", "ரத்து செய்ய வேண்டாம்"])
def test_dont_cancel_drops_the_return_and_books_a_delivery(fake, text):
    c = proposed(fake, "rto")
    c.say(text)
    assert not c.conv.context.get("pending") and c.conv.state == "COLLECTING_SLOT" and c.total_writes() == 0
    c.say("yes")  # nothing is pending, so this cannot return the parcel
    assert c.total_writes() == 0


# ------------------------------------------------------------ context from the previous message
@pytest.mark.parametrize("text,state,pending", [("the first one", "AWAITING_CONFIRMATION", "prepaid"), ("pehla wala", "AWAITING_CONFIRMATION", "prepaid"),
                                                ("the second one", "COLLECTING_SLOT", None), ("doosra", "COLLECTING_SLOT", None),
                                                ("दूसरा वाला", "COLLECTING_SLOT", None), ("இரண்டாவது", "COLLECTING_SLOT", None),
                                                ("some other day", "COLLECTING_SLOT", None)])
def test_a_choice_refers_to_what_was_offered(fake, text, state, pending):
    c = Chat(fake, "COD_NOT_READY", "en")
    c.say("I have no cash")
    c.say(text)
    assert c.conv.state == state and (c.conv.context.get("pending") or {}).get("type") == pending
    assert c.total_writes() == 0


def test_an_ordinal_without_an_offer_is_asked_again(fake):
    c = Chat(fake, "CUSTOMER_REFUSED", "en")
    c.say("the second one")
    assert c.conv.state == "WAITING_FOR_CUSTOMER" and not c.conv.context.get("pending")


def test_changing_the_day_of_a_proposal(fake):
    c = proposed(fake, "reattempt")
    c.say("no, some other day")
    assert not c.conv.context.get("pending") and c.conv.state == "COLLECTING_SLOT"
    c.say("yes")
    assert c.total_writes() == 0
