"""Opt-outs: a missed "stop messaging me" keeps messaging somebody who said no.

On 24 Dec 2026 a check with newly written wordings found 21 of 60 opt-outs missed, among them STOP in Hindi and Tamil script.
The messages below are our own, in four languages, with look-alikes that must not silence a customer for good.
"""
import pytest

from app.agents.consent import answer
from app.agents.nlu_rules import classify

OPT_OUTS = {
    "en": [
        "Do not contact me again", "Stop texting me", "take my mobile number off your list", "I don't want any more messages from you",
        "Unsubscribe me please", "quit messaging", "Remove me from this", "No more messages please", "Leave me alone",
        "Don't ever message this number again", "Please delete my number", "cancel these messages", "I didn't agree to get these messages, stop it",
        "Enough messages, stop now", "block me from your list", "opt me out", "please end these texts", "Stop sending me updates",
        "don't send me anything else", "you people keep messaging, stop", "Kindly stop these notifications", "I would like to opt out",
        "please don't contact this number", "stop bothering me", "I don't wish to be contacted", "Take us off your list", "No more texts",
        "turn off these updates", "enough of these messages", "please don't text here again", "Please stop", "STOP please",
        "stop pestering me with this", "never contact me again", "delete me from your system", "I do not want you messaging me",
        "do not disturb me again", "I'm opting out",
    ],
    "hinglish": [
        "mujhe message mat karo", "dobara message mat bhejna", "mera number hata do", "aur message nahi chahiye", "ye messages band karo",
        "mujhe pareshan mat karo", "list se mera naam hatao", "baar baar message mat karo yaar", "WhatsApp karna band karo",
        "mujhse contact mat karo", "aage se koi message na bheje", "number delete kar do mera", "message bhejna bandh kijiye", "unsubscribe kar do",
        "bas karo ye messages", "mujhe koi update nahi chahiye, message mat karo", "mera naam list se nikal do", "humein tang mat karo",
        "contact karna band karo", "is number par kuch mat bhejo", "bhai message karna chhod do", "number remove kar do mera",
        "mujhe disturb mat kijiye", "koi message mat bhejiye ab", "notifications band kar do", "stop karo", "aap log mujhe spam mat karo",
        "system se mera number delete karo", "please ab message mat karna",
    ],
    "hi": [
        "मुझे दोबारा मैसेज मत भेजना", "मेरा नंबर हटा दो", "ये मैसेज बंद करो", "मुझे परेशान मत करो", "अपनी लिस्ट से मेरा नाम हटा दीजिए",
        "अब कोई मैसेज नहीं चाहिए", "संपर्क करना बंद करें", "आगे से मैसेज न भेजें", "मुझसे संपर्क मत करो", "स्टॉप", "मेरा नंबर डिलीट कर दो",
        "बार बार मैसेज करना बंद करो", "मेरा नाम सूची से निकाल दीजिए", "हमें तंग मत करो", "इस नंबर पर मैसेज मत भेजो", "अब और मैसेज नहीं",
        "प्लीज़ स्टॉप", "स्टॉप करो", "मुझे डिस्टर्ब न करें", "कॉन्टैक्ट करना बंद करो", "सारे मैसेज बंद कर दीजिए", "नंबर डिलीट कर दो मेरा",
    ],
    "ta": [
        "இனி மெசேஜ் அனுப்பாதீங்க", "என் நம்பரை நீக்கிடுங்க", "மெசேஜ் அனுப்புறதை நிறுத்துங்க", "என்னை தொந்தரவு செய்யாதீங்க", "எனக்கு மெசேஜ் வேண்டாம்",
        "என்னை தொடர்பு கொள்ள வேண்டாம்", "லிஸ்ட்ல இருந்து என் பேரை எடுத்துடுங்க", "இந்த மெசேஜ் எல்லாம் நிறுத்துங்க", "ஸ்டாப்",
        "திரும்ப மெசேஜ் பண்ணாதீங்க", "enakku message anuppadheenga", "message pannadhinga", "என் பேரை லிஸ்ட்ல இருந்து நீக்குங்க",
        "தொல்லை பண்ணாதீங்க", "ஸ்டாப் பண்ணுங்க", "இந்த நம்பரை டெலீட் பண்ணுங்க", "மெசேஜ் அனுப்புறதை ஸ்டாப் பண்ணுங்க",
        "இனிமே என்னை காண்டாக்ட் பண்ணாதீங்க", "அப்டேட் எல்லாம் நிறுத்துங்க", "inime message pannatheenga", "msg venda", "tholla pannadheenga",
        "மெசேஜ் எதுவும் வேண்டாம்",
    ],
}
NO_OPT_OUTS = [
    "Stop at the gate and call me", "Don't call, just message me", "Please stop the delivery, I'm away till Friday", "don't send it today",
    "Remove the old address", "send me a message when he arrives", "call mat karo, message kar do", "aaj mat bhejo", "purana address hata do",
    "delivery boy ko bolo gate par ruke", "आज मत भेजो", "पुराना पता हटा दो", "कॉल मत करो, मैसेज करो", "இன்னைக்கு அனுப்பாதீங்க",
    "கால் வேண்டாம், மெசேஜ் பண்ணுங்க", "Remove my old number and use this one", "delete the wrong number, call my wife",
    "Don't call me, just message", "stop near the temple", "Can you stop by tomorrow evening?", "please stop the return, I want it",
    "don't contact my neighbour, come to me", "don't send me the wrong size again", "cancel this order", "end of the street, blue gate",
    "take it off the porch", "Don't disturb the baby, knock softly", "take me to an agent", "block B, flat 4", "remove the COD charge",
    "purana number hata do, naya number le lo", "mera address list mein nahi hai", "gaadi gate par stop karna",
    "ghanti mat bajana, message kar dena", "delivery boy ne mujhe pareshan kiya", "पुराना नंबर हटा दो, नया ले लो", "घंटी मत बजाना",
    "आज कोई मैसेज नहीं आया", "मुझे मैसेज नहीं मिला", "पार्सल परेशान कर रहा है", "பழைய நம்பரை நீக்கிட்டு புது நம்பர் போடுங்க",
    "பஸ் ஸ்டாப் பக்கத்துல வீடு", "பஸ் ஸ்டாப்", "எனக்கு மெசேஜ் வரல", "ரிட்டர்னை நிறுத்துங்க, எனக்கு வேணும்", "message vandhuchu, sari",
    "I did not get any message", "no message received from the rider", "send updates on this number", "do not cancel, I need it", "update my number",
    "cancel the update to my address", "don't send it at 9, disturb hota hai", "stop, I will keep the parcel", "end time kya hai",
    "I never text and drive, call later", "bus stop ke paas",
]
MESSAGES = [(lang, t) for lang, xs in OPT_OUTS.items() for t in xs]


@pytest.mark.parametrize("lang, text", MESSAGES, ids=[t for _, t in MESSAGES])
def test_it_ends_the_messages(lang, text):
    """On its own, and as the answer to any proposal: a pending yes/no question must not hide it."""
    u = classify(text, conversation_language=lang)
    assert [u.intent, *(answer(text, u, p) for p in ("reattempt", "rto", "prepaid"))] == ["opt_out"] * 4


@pytest.mark.parametrize("text", NO_OPT_OUTS)
def test_a_look_alike_does_not(text):
    assert classify(text).intent != "opt_out"


@pytest.mark.parametrize("text", ["நீங்க வேஸ்ட், தொல்லை பண்ணாதீங்க", "tum log bekaar ho, mujhe pareshan mat karo", "तुम बेकार हो, मुझे परेशान मत करो"])
def test_anger_is_answered_politely_and_is_no_opt_out(text):
    """The gold conversations close such a chat politely; only "don't bother me" on its own ends the messages."""
    assert classify(text).intent != "opt_out"


@pytest.mark.parametrize("stop", ["स्टॉप", "ஸ்டாப்", "STOP please", "opt me out"])
def test_after_it_nothing_is_sent(fake, stop):
    """Through the whole agent, in the middle of a confirmation: one goodbye, the TMS flag, then silence."""
    from fastapi.testclient import TestClient

    from app.main import app
    awb = next(iter(fake.shipments))
    with TestClient(app) as api:
        cid = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": fake.api_key}).json()["conversation_id"]

        def say(text):
            return api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": text}]}).json()["messages"]
        say("deliver tomorrow evening")
        assert len(say(stop)) == 1
        assert say("yes") == [] and say("hello?") == []
    assert fake.shipments[awb]["opted_out"] is True
    assert {op for (_, op), n in fake.write_counts.items() if n} == {"opt-out"}
