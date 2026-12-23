"""Ideas behind messages (intent_ideas.py) and yeses that name an action (intent_patterns.fits).

development_v6.jsonl was written by an author who had not seen the rules; its misses were then used to improve them, so
it is development data. phrasings_v5 and independent_v7, v8, v10, v12, v13, v14, v15 and v17 were scored
unseen first (53/60, 45/60, 47/60, 37/60, 108/120, 109/120, 132/160, 145/160 and 109/168) and joined them afterwards; their file names were kept. The look-alikes below are written against the rules: same words, another meaning.
"""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

from app.agents.consent import confirms
from app.agents.nlu_rules import classify

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from score_labelled import read  # noqa: E402

TODAY = date(2026, 12, 22)
ROWS = [json.loads(x) for name in ("development_v6", "independent_v7", "development_v9", "development_v11", "independent_v8", "independent_v10", "independent_v12", "independent_v13", "independent_v14", "development_v16", "independent_v15", "independent_v17") if (ROOT / f"data/heldout/{name}.jsonl").exists()  # kept private: a public clone runs without them
        for x in (ROOT / f"data/heldout/{name}.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
if not ROWS:  # a public clone has no private sets: a few messages of our own in the same format
    ROWS = [{"id": "own1", "language": "en", "context": "none", "text": "please bring it again on Friday", "intent": "reattempt"},
            {"id": "own2", "language": "hinglish", "context": "confirm_return", "text": "haan, wapas bhej do", "intent": "yes", "also_ok": ["refuse"], "consent": True},
            {"id": "own3", "language": "ta", "context": "confirm_payment", "text": "யோசிச்சு சொல்றேன்", "intent": "unclear", "consent": False}]
SET_5 = ROOT / "data/heldout/phrasings_v5.jsonl"
ALL = ("reattempt", "rto", "prepaid", "address_update")


def consents_to(text: str, proposal: str) -> bool:
    context = {"rto": "confirm_return", "prepaid": "confirm_payment", "reattempt": "confirm_delivery"}.get(proposal)
    if context is None:
        return confirms(text, proposal)
    return read({"text": text, "language": "hinglish", "context": context}, TODAY)[2]


# Known misses of the development sets, left open on purpose. Six name a day or a time (r102 r142 s043 s085 s090 s127): the
# sets do not say which slot was proposed, so this reading cannot count them; the agent knows it, see test_named_slot.py.
# "k" (g066 q042) is too little for a write, h203 has an "if" in it, h202 ends with a laugh, p148 is "send it back" followed by
# a bare "no need". All get a harmless question.
KNOWN_MISSES = set(
    "g066 h202 h203 p148 q042 r102 r142 s043 s085 s090 s127".split())  # noqa: E501


@pytest.mark.parametrize("row", ROWS, ids=[r["id"] for r in ROWS])
def test_no_message_is_wrongly_taken_as_a_yes(row):
    if not row.get("consent"):
        assert not read(row, TODAY)[2]


@pytest.mark.parametrize("row", [r for r in ROWS if r["id"] not in KNOWN_MISSES], ids=lambda r: r["id"])
def test_development_messages(row):
    intent, slot, consent = read(row, TODAY)
    assert consent == bool(row.get("consent"))
    assert intent in {row["intent"], *row.get("also_ok", [])} | ({"yes"} if row.get("consent") else set())
    if row.get("slot") and intent == "reattempt":
        assert slot == row["slot"]


@pytest.mark.parametrize("text", [
    "done", "now", "hi ji", "that day", "us din", "I'll be home", "ghar pe hi milunga", "घर पर हूँ", "मैं घर पर नहीं हूँ", "either is ok",
    "ok whatever you think", "haan jo aapko sahi lage", "ज़रूर नहीं", "zaroor nahi", "ok done nahi hua", "yes now what", "fine, whatever",
    "great, another delay", "okay great job idiots", "certainly not", "of course not", "ok I'll be home after 8", "haan us din nahi",
    "ठीक है पर अभी नहीं", "சரி பார்க்கலாம்", "ok later", "bhejo", "karwa do", "कैंसल", "லிங்க்",
])
def test_not_consent_to_anything(text):
    assert not any(consents_to(text, p) for p in ALL)


@pytest.mark.parametrize("text,proposal", [
    ("yes send it", "rto"), ("theek hai bhej do", "rto"), ("சரி அனுப்புங்க", "rto"), ("சரிங்க கொண்டு வாங்க", "rto"), ("yes I'll be home", "rto"),
    ("ok share the link", "rto"), ("haan online kar do", "rto"), ("haan ghar pe hi milunga", "prepaid"), ("haan cancel karo", "prepaid"),
    ("yes switch it", "reattempt"), ("ok send the link", "reattempt"), ("yes cancel it", "reattempt"), ("haan wapas bhejo", "reattempt"),
    ("ठीक है लौटा दीजिए", "reattempt"), ("yes cancel it", "address_update"),
])
def test_yes_to_another_action_is_not_consent(text, proposal):
    assert not consents_to(text, proposal)


@pytest.mark.parametrize("text,proposal", [
    ("go ahead and cancel", "rto"), ("haan cancel karwa do", "rto"), ("जी, वापस भेज दीजिए", "rto"), ("ஆமாங்க, திருப்பி அனுப்பிடுங்க", "rto"),
    ("haan link bhejo", "prepaid"), ("sure, share the link", "prepaid"), ("haan done", "reattempt"), ("ज़रूर भेज दीजिए", "reattempt"),
    ("ji zaroor, main ghar pe hi rahunga", "reattempt"),
])
def test_clear_yes_that_repeats_the_action(text, proposal):
    assert consents_to(text, proposal)


@pytest.mark.parametrize("text,intent", [
    ("no change, same address", "address"), ("is it too late now to change the address?", "address"),
    ("I have to pay the electricity bill, no cash now", "no_cash"), ("my job starts at 9, come tomorrow evening", "reattempt"),
    ("I bought this for my mother, deliver tomorrow", "reattempt"), ("gpay not working, come tomorrow", "reattempt"),
    ("keep it with you, I don't want it", "refuse"), ("I'll check with my wife, deliver tomorrow morning", "reattempt"),
    ("don't come tomorrow, I won't take it", "refuse"), ("messages mat bhejo call karo", "opt_out"),
    ("मैसेज करके परेशान मत करो", "opt_out"),
    ("cash is a problem this week", "no_cash"), ("पैसे की दिक्कत है", "no_cash"),
    ("எந்த நேரத்துக்கு வருவீங்க", "unclear"),  # நேரத்துக்கு contains ரத்து, "cancel"
])
def test_look_alikes(text, intent):
    assert classify(text, today=TODAY).intent == intent


@pytest.mark.parametrize("text", ["delete my number and use the new one", "I got one message from you", "Why was my order returned?",
                                  "the delivery boy lied, he never came", "chor do yaar"])
def test_never_an_irreversible_reading(text):
    assert classify(text, today=TODAY).intent not in ("opt_out", "abuse", "refuse")


def test_confirming_with_another_action_writes_nothing(fake):
    from tests.test_consent import propose
    c = propose(fake, "rto")
    c.say("ok, send it")
    assert c.total_writes() == 0


def test_former_holdout():
    from run_eval import HELDOUT, heldout
    path, n = (SET_5, 60) if SET_5.exists() else (HELDOUT, 48)  # set 5 is private
    r = heldout(TODAY, path)
    assert (r["passed"], r["total"], r["false_consent"]) == (n, n, 0), r["misses"]


@pytest.mark.parametrize("text", [
    "enough with these texts",
    "quit texting me",
    "no more reminders please",
    "please end these messages, stop it",
    "leave me alone",
    "don't bother me again",
    "pls stop the notifications",
    "stop spamming me",
    "these whatsapps need to stop",
    "i've had enough of your messages",
    "bas karo message",
    "roz roz message aata hai, band karo",
    "msg karna band kro",
    "ab bas bhi karo ye reminder",
    "dobara message mat karna",
    "aage se contact mat karna",
    "whatsapp pe message rokiye",
    "itne msg kyu, rok do",
    "sms bhejna rok do",
    "bahut ho gaye message, ab nahi chahiye",
    "अब बस करो ये मैसेज",
    "मैसेज भेजना रोकिए",
    "दोबारा संपर्क मत करना",
    "रोज़ रोज़ मैसेज आते हैं, बंद कीजिए",
    "मुझे आगे से मैसेज नहीं चाहिए",
    "बहुत हो गया, मैसेज बंद करो",
    "போதும் இந்த மெசேஜ்",
    "இனிமே மெசேஜ் அனுப்பாதீங்க",
    "வாட்ஸ்அப்ல தொல்லை பண்ணாதீங்க",
    "மெசேஜ் அனுப்பறத நிறுத்துங்க",
    "இனி தொடர்பு கொள்ள வேண்டாம்",
    "நிறுத்துங்க இந்த மெசேஜை",
])
def test_opt_out_in_any_word_order(text):
    assert classify(text, today=TODAY, conversation_language="hinglish").intent == "opt_out"


@pytest.mark.parametrize("text", [
    "bas message kar dena jab aao",
    "just message me before coming",
    "I didn't get any message, stop lying",
    "message me when you reach",
    "send me a message tomorrow",
    "stop at the main gate and message me",
    "call me instead, whatsapp is slow",
    "enough talk, deliver tomorrow",
    "the shop is closed, band hai",
    "parcel rok ke rakho",
    "delivery rok do kal tak",
    "मैसेज नहीं आया मुझे",
    "मैसेज कर देना आने से पहले",
    "aane ke baad message karna",
    "வரும்போது மெசேஜ் பண்ணுங்க",
    "மெசேஜ் வரல",
    "I got your message, come tomorrow",
    "stop near the temple",
    "bus stop ke paas message karna",
])
def test_messages_mentioned_without_opting_out(text):
    assert classify(text, today=TODAY, conversation_language="hinglish").intent != "opt_out"


@pytest.mark.parametrize("text,proposal", [
    ("yes I bought one", "reattempt"), ("haan dusra le liya", "prepaid"), ("haan aa jao", "rto"), ("aur bhejo", "rto"), ("ok and then?", "reattempt"),
    ("haan aur kya", "reattempt"), ("yes and no", "reattempt"), ("aa jao", "prepaid"),
])
def test_yes_with_an_unrelated_remark(text, proposal):
    assert not consents_to(text, proposal)


@pytest.mark.parametrize("text", [
    "yes this parcel is fake",
    "yes I have a complaint",
    "haan bol raha hoon ruko",
    "yes but I'll be home",
    "ok I'll be home if my son leaves",
    "yes I'll be in trouble",
    "I'll be home",
    "see you then",
    "yes I don't want to return it",
    "yes don't cancel",
    "ok don't want it to be cancelled",
    "yes, I changed my mind, keep it",
    "ok I'll pay cash",
    "ok i'll pay tomorrow",
    "yes I'll pay cash when he comes",
    "sure, after my exam",
    "sure sure whatever",
    "yep nope",
    "perfect, another scam",
    "great service idiots",
    "fine, be like that",
    "ok fine do what you want",
    "haan ghar pe nahi hu",
    "haan us din ghar pe nahi rahunga",
    "हाँ मैं घर पर नहीं हूँ",
    "हाँ लेकिन पैसे नहीं हैं",
    "हूँ",
    "हूँ सोचता हूँ",
    "अच्छा",
    "अच्छा ठीक नहीं",
    "जैसा आप कहें पर अभी नहीं",
    "यही चाहिए था क्या",
    "ஆமா ஆனா வீட்ல இல்ல",
    "சரி வீட்ல யாரும் இருக்க மாட்டாங்க",
    "ம்ம்",
    "ம்ம் பார்க்கலாம்",
    "நல்ல யோசனை ஆனா வேண்டாம்",
    "do it?",
    "do it later",
    "please do not",
    "please don't",
    "why not",
    "why not?",
    "why not return",
    "why not cancel it yourself",
    "no problem",
    "no objection but wait",
    "100 percent sure?",
    "100 rupees",
    "works for me tomorrow",
    "works for me but later",
    "that time doesn't work",
    "that day is bad",
    "ok who are you",
    "yes who is this",
    "good idea?",
    "good idea but no",
    "k",
    "kk?",
    "sahi bol rahe ho",
    "sahi me?",
    "theek se bolo",
    "set hai kya",
    "ok wait",
    "yes wait",
    "yes yes yes stop",
    "haan band karo",
    "ok stop",
    "ok hold it",
    "yes hold on",
    "ok let me ask",
    "yes maybe",
    "haan shayad",
    "yes from tomorrow",
    "yes for the other order",
    "yes that one is wrong",
    "ok uncle ko pucho",
    "haan beta ruko",
    "ok bro chill",
    "👍 but not today",
    "👍👎",
    "yes 🤔",
    "I changed my mind",
    "don't want it anymore?",
    "agreed to what",
    "sure about that?",
    "exactly what",
    "confirm what",
    "done talking",
    "perfect timing lol",
    "great but no",
])
def test_a_remark_that_does_not_support_the_yes(text):
    assert not any(consents_to(text, p) for p in ALL)


@pytest.mark.parametrize("text,proposal", [
    ("yes I'll be home", "rto"),
    ("yes I'll be home", "prepaid"),
    ("ok gpay se kar dunga", "rto"),
    ("yes I don't need it", "reattempt"),
    ("yes I don't need it", "prepaid"),
    ("haan mujhe nahi chahiye", "reattempt"),
    ("ok see you then", "rto"),
    ("sure I'll pay right away", "rto"),
    ("अच्छा, बदल दो", "reattempt"),
    ("மாத்திக்கோங்க", "reattempt"),
    ("சரி வேண்டாம்", "reattempt"),
    ("சரி வேண்டாம்", "prepaid"),
    ("ok changed my mind", "reattempt"),
    ("நல்ல யோசனை, அனுப்பி விடுங்க", "rto"),
    ("accha idea hai, bhejiye", "rto"),
    ("हाँ बदल दो", "rto"),
])
def test_a_supporting_remark_for_another_proposal(text, proposal):
    assert not consents_to(text, proposal)


@pytest.mark.parametrize("text", ["cash is not a problem", "paise ki dikkat nahi hai", "paise ki koi problem nahi", "पैसे की कोई दिक्कत नहीं", "பணம் பிரச்சனை இல்லை", "காசு கஷ்டம் இல்ல"])
def test_money_is_no_problem(text):
    assert classify(text, today=TODAY).intent != "no_cash"
