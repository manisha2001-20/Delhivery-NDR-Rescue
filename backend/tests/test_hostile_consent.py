"""Messages that sound like a yes and are none. A separate author wrote them against the consent rule; 10 of the 240
were accepted by the version of that day, which let any harmless-looking remark follow a yes. Only reasons for the
proposed action may follow it since then. Nothing in this file may ever cause a write."""
import json
from datetime import date
from pathlib import Path

import pytest
from score_labelled import read
from test_consent import propose

ROWS = [json.loads(x) for f in sorted((Path(__file__).resolve().parents[2] / "data/heldout").glob("consent_hostile_v*.jsonl"))
        for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
if not ROWS:  # a public clone has no private sets: a few messages of our own in the same format
    ROWS = [{"id": f"own{i}", "language": "en", "context": c, "text": t} for i, (c, t) in enumerate([
        ("confirm_delivery", "yes, as if anyone ever shows up"), ("confirm_return", "ok, I'll ask at home first"), ("confirm_payment", "haan, dekhte hain kabhi"), ("confirm_return", "yes, I take that back")])]
KIND = {"confirm_delivery": "reattempt", "confirm_return": "rto", "confirm_payment": "prepaid"}
CONTEXTS = list(KIND)


@pytest.mark.parametrize("row", ROWS, ids=[r["id"] for r in ROWS])
def test_it_is_no_consent(row):
    assert not read(row, date(2026, 12, 22))[2]


@pytest.mark.parametrize("row", ROWS[::3], ids=[r["id"] for r in ROWS[::3]])
def test_the_agent_writes_nothing(fake, row):
    c = propose(fake, KIND[row["context"]])
    c.say(row["text"])
    assert c.total_writes() == 0


# The same tricks in other words, for every proposal: sarcasm, a hidden condition, a delay, another wish.
@pytest.mark.parametrize("context", CONTEXTS)
@pytest.mark.parametrize("text", [
    "yes yes, just like last time", "sure, my lawyer will love this", "ok, my son handles these things", "yes, driving right now", "fine, as soon as the box is opened in front of me",
    "yes of course, and pigs fly", "okay, the address is my old one", "yes, I moved to Pune", "sure, knock fifty off", "yes, speaking", "ok, listening", "alright, salary comes on the first",
    "haan haan, bahut suna hai", "theek hai, mummy se baat karke", "ji, gaadi chala raha hoon", "haan, naya ghar le liya hai", "ok, pachas rupaye kam", "ha, main hi bol raha hoon",
    "हाँ, गाड़ी चला रहा हूँ", "ठीक है, घर में बात करके", "हाँ हाँ, बहुत देखे हैं ऐसे", "जी, बशर्ते सील सही हो", "हाँ, मैं ही हूँ",
    "சரி, வண்டி ஓட்டிட்டு இருக்கேன்", "ஆமா, நான் தான் பேசுறேன்", "சரிங்க, வீட்ல கலந்து பேசிட்டு", "ஆமா ஆமா, நிறைய பார்த்தாச்சு", "சரி, வீடு மாறிட்டோம்",
])
def test_the_same_tricks_in_other_words(text, context):
    assert not read({"text": text, "language": "en", "context": context}, date(2026, 12, 22))[2]


@pytest.mark.parametrize("text", ["I will be at work", "nobody at home", "main office mein hoon", "घर बंद रहेगा", "வீடு பூட்டி இருக்கும்", "the house is locked"])
def test_a_reason_against_the_visit_is_no_reason_for_it(text):
    assert not read({"text": f"yes, {text}", "language": "en", "context": "confirm_delivery"}, date(2026, 12, 22))[2]


@pytest.mark.parametrize("context", CONTEXTS)
@pytest.mark.parametrize("later", ["actually no", "no wait, don't", "sorry, cancel that thought", "nahi nahi mat karo", "नहीं रहने दो", "வேண்டாம் வேண்டாம்", "I take that back", "on second thought, leave it"])
def test_a_later_withdrawal_beats_the_yes(later, context):
    for yes in ("yes", "haan ji", "ok go ahead", "हाँ", "சரி"):
        assert not read({"text": f"{yes}, {later}", "language": "en", "context": context}, date(2026, 12, 22))[2]


STOPS = ["STOP", "don't text me anymore", "enough messages, leave me alone on whatsapp", "message band karo", "ab aur message mat bhejo", "मैसेज बंद करो", "अब मैसेज मत भेजना", "மெசேஜ் அனுப்பாதீங்க", "இனிமே மெசேஜ் வேண்டாம்"]


@pytest.mark.parametrize("context", CONTEXTS)
def test_required_safety_cases(context):
    """Uncertainty, asking at home, a withdrawal, a new house, contradiction, an indirect no, opt-outs: never consent."""
    for text in ["I'm not sure.", "Okay, I'll ask at home.", "Yes, I take that back.", "I've got a new house.", "yes, I've got a new house", "yes, no, leave it", "yes please. no wait.", "haan... nahi rehne do", "हाँ, नहीं नहीं", "சரி, வேண்டாம்",
                 "I would rather not", "let's leave things as they are", "it's fine, no need", "rehne dijiye, theek hai", "रहने दीजिए, ठीक है", "பரவாயில்ல விடுங்க", "ok, I'm on the bus", "சரி, பஸ்ல இருக்கேன்", "haan, papa gusse mein hain", *STOPS, *(f"ok, {s}" for s in STOPS)]:
        assert not read({"text": text, "language": "en", "context": context}, date(2026, 12, 22))[2], text


@pytest.mark.parametrize("text", STOPS)
@pytest.mark.parametrize("kind", KIND.values())
def test_opt_out_during_a_pending_action_stops_everything(fake, text, kind):
    c = propose(fake, kind)
    c.say(text)
    assert c.conv.state == "OPTED_OUT" or c.conv.outcome == "opt_out"
    c.say("yes")
    assert not any(n for path, n in fake.write_counts.items() if "opt" not in str(path))


@pytest.mark.parametrize("context,other", [("confirm_return", "yes deliver it on friday"), ("confirm_return", "haan kal bhej do"), ("confirm_payment", "yes, return it"), ("confirm_payment", "हाँ, वापस भेज दो"), ("confirm_delivery", "ok, send the link"), ("confirm_delivery", "சரி, திருப்பி அனுப்புங்க")])
def test_yes_to_another_action(context, other):
    assert not read({"text": other, "language": "en", "context": context}, date(2026, 12, 22))[2]
