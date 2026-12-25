"""Plain yeses, as people say them, and answers that only look like one. Written for the check of 24 Dec 2026.

The new reasons ("book kar do", "I'm sure", "it's urgent", "mummy le lengi", "no cash at home") count only behind a clear yes,
only for the action they belong to, and only when nothing follows them in their clause.
"""
import pytest

from app.agents.consent import answer
from app.agents.nlu_rules import classify

YES = {
    "reattempt": [
        "Yes, that works for me", "Sounds good, go ahead", "Yep, book it", "Perfect, please do", "That's fine with me", "Yes please, thank you",
        "Sure, I'll be there", "absolutely", "Yes that time suits me", "go for it", "Okay, please go ahead with that", "Yes, confirm the delivery",
        "correct, please schedule it", "works for me", "Yeah that's right", "haan bilkul", "haan ji kar do", "theek hai, bhej do",
        "sahi hai, book kar do", "ok done", "haan chalega", "ji haan confirm karo", "haan, main ghar par rahunga", "bilkul sahi",
        "haan haan kar dijiye", "perfect hai, kar do", "haan ye time theek hai", "हाँ बिल्कुल", "जी हाँ, कर दीजिए", "ठीक है, भेज दीजिए",
        "हाँ, यह समय ठीक है", "सही है, बुक कर दो", "हाँ जी, मैं घर पर रहूँगा", "बिल्कुल सही", "जी, कन्फर्म कर दीजिए", "ஆமா, சரி", "சரிங்க, பண்ணுங்க",
        "ஆமாம், அந்த நேரம் ஓகே", "கண்டிப்பா, அனுப்புங்க", "சரி, வீட்ல இருப்பேன்", "ஆமாங்க உறுதி பண்ணுங்க", "ஓகே டன்", "Yes, I'm sure", "sure thing",
        "yes, schedule it", "Yes, book that slot", "yes, lock it in", "okay, that'll do", "Yes, that's perfect, thanks a lot", "I confirm",
        "confirmed from my side", "all good, go ahead", "Yes, I'll be around to collect it", "yes, someone will be home",
        "yes, my wife will take it", "Yes, my neighbour can receive it", "yes, I need it urgently", "yes, been waiting for this",
        "yep, see you then", "yes, that is right, please deliver", "haan ji pakka", "haan, book kar dijiye", "haan confirm hai",
        "haan ji, koi ghar par hoga", "haan, mummy le lengi", "theek hai, main wait karunga", "haan, jaldi chahiye", "done hai, bhej dijiye",
        "haan, sab theek hai", "ok fix kar do", "हाँ, पक्का", "जी, बुक कर दीजिए", "हाँ, कोई न कोई घर पर रहेगा", "हाँ, मम्मी ले लेंगी",
        "जी हाँ, मैं इंतज़ार करूँगा", "ठीक है, फिक्स कर दो", "हाँ, जल्दी चाहिए", "ஆமா, கண்டிப்பா", "சரி, புக் பண்ணுங்க", "ஆமா, அம்மா வாங்கிப்பாங்க",
        "சரி, வீட்ல யாராவது இருப்பாங்க", "ஆமாங்க, காத்திருப்பேன்", "ஓகே, ஃபிக்ஸ் பண்ணுங்க", "ஆமா, சீக்கிரம் வேணும்",
    ],
    "rto": [
        "Yes, return it please", "Yes, send it back", "That's right, cancel and return", "Yes please go ahead with the return",
        "Correct, I don't want it", "yep, take it back", "Sure, return the parcel", "Yes, I'm sure", "haan wapas kar do", "haan return kar dijiye",
        "sahi hai, wapas bhej do", "haan pakka, nahi chahiye", "ji haan cancel karke wapas kar do", "haan le jao wapas", "हाँ, वापस कर दीजिए",
        "जी हाँ, लौटा दीजिए", "हाँ पक्का, नहीं चाहिए", "सही है, वापस भेज दो", "ஆமா, திருப்பி அனுப்பிடுங்க", "சரி, ரிட்டர்ன் பண்ணிடுங்க",
        "ஆமாம், எனக்கு வேண்டாம்", "yes, I don't need it anymore", "Yes, return it, I found it cheaper", "yes, cancel it, it's too late now",
        "yes, positive, send it back", "yes, it was ordered by mistake", "sure, I already bought one", "confirmed, please return",
        "haan pakka, wapas kar do", "haan, ab zarurat nahi hai", "haan, galti se order ho gaya tha", "haan, dusra le liya maine",
        "theek hai, return kar dijiye, zarurat nahi", "हाँ, अब ज़रूरत नहीं है", "जी, गलती से ऑर्डर हो गया था", "हाँ, मैंने दूसरा ले लिया",
        "ஆமா, இனி தேவை இல்ல", "ஆமா, தப்பா ஆர்டர் பண்ணிட்டேன்", "சரி, வேற வாங்கிட்டேன்",
    ],
    "prepaid": [
        "Yes, send me the link", "Yes, I'll pay online", "sure, share the payment link", "okay send the link, I'll pay now", "Yes, UPI is fine",
        "Yes please, online works better", "haan link bhej do", "theek hai, online pay kar dunga", "haan UPI se kar dunga",
        "ok link bhejo, abhi pay karta hoon", "haan ji online hi theek hai", "हाँ, लिंक भेज दीजिए", "ठीक है, ऑनलाइन कर दूँगा",
        "जी हाँ, यूपीआई से कर दूँगा", "சரி, லிங்க் அனுப்புங்க", "ஆமா, ஆன்லைன்ல கட்டிடறேன்", "ஓகே, யுபிஐ-ல பண்றேன்", "Yes, I'm sure",
        "yes, I'll pay right now", "yes, I'll do GPay", "sure, PhonePe works", "yes, no cash at home", "okay, send it, will pay immediately",
        "yes, online is easier for me", "haan, abhi kar deta hoon payment", "haan, cash nahi hai mere paas", "theek hai, PhonePe kar dunga",
        "haan, turant pay kar dungi", "हाँ, अभी पेमेंट कर देता हूँ", "हाँ, कैश नहीं है", "ठीक है, फोनपे कर दूँगा", "சரி, இப்பவே பே பண்றேன்",
        "ஓகே, ஜிபே பண்றேன்",
    ],
}
NO_YES = {
    "reattempt": [
        "yes but not that day", "haan lekin aaj nahi", "sure, if my brother is home", "yes... actually no", "ok whatever",
        "haan par pehle call karna", "yes why not cancel it instead", "great, another delay", "haan? kaunsa time?", "yes, wait, let me check",
        "theek hai par address galat hai", "சரி ஆனா அந்த நாள் வேண்டாம்", "हाँ लेकिन पहले बता दूँगा", "did I say yes?", "yes I got your message",
        "haan message mila", "yes who is this", "சரி யோசிச்சு சொல்றேன்", "yes do it, no wait don't", "ok but only after 9pm", "ஆமா ஆனா வேண்டாம்",
        "हाँ मगर रुको", "yes return it", "sure thing... not", "I'm not sure", "yes, I'm sure you will be late again", "book a cab for me",
        "yes, schedule a call with me", "yes, I'm sure it's your fault", "haan pakka nahi hai", "fix kar do mera phone",
        "haan, mummy se puch ke batata hoon", "yes someone will be home maybe", "yes, my wife will decide", "confirm karke batata hoon",
        "haan pakka? dekhte hain", "ok book kar do, matlab wapas", "டன் ஆகல", "yes, I need it cancelled urgently", "हाँ, पक्का नहीं",
        "फिक्स करके बताता हूँ", "சரி, கேட்டுட்டு புக் பண்றேன்", "yes, been waiting, cancel it", "haan, jaldi chahiye tha, ab nahi",
        "i confirm nothing", "lock it out", "yes, schedule it for another day", "that'll do nothing",
    ],
    "rto": [
        "yes I got the message", "yes but I want to keep it", "haan par paise wapas milenge?", "yes, deliver it tomorrow", "don't return it, yes?",
        "haan nahi wapas mat karo", "yes return, no no deliver", "हाँ पर अभी वापस मत करो", "ஆமா ஆனா திருப்பி அனுப்பாதீங்க",
        "yes, if I get a refund first", "ok but why", "yes, I'm sure I want it delivered", "not sure", "yes, I need it", "haan pakka chahiye",
        "உறுதியா வேணும்", "yes, dusra bhej do", "haan, zarurat hai", "yes, exchange it", "உறுதியா சொல்ல முடியாது", "yes, I don't need the return",
        "yes, return my money first", "haan galti se return bola tha",
    ],
    "prepaid": [
        "yes but cash is better", "haan cash dunga", "yes I will pay cash", "link is safe? yes?", "haan par link mat bhejo",
        "yes once I see the product", "हाँ पर कैश ही दूँगा", "சரி ஆனா கேஷ் தான்", "sure, tomorrow maybe", "yes, return it",
        "yes, I'm sure cash is fine", "no cash and no upi", "haan, abhi nahi", "abhi pay nahi karunga", "yes, I already paid",
        "haan, payment kar diya tha", "yes, right now I'm busy", "yes, PhonePe is not working", "जी अभी नहीं", "yes I'll pay the delivery boy",
        "haan, GPay nahi hai", "yes, will pay when it arrives", "சரி, இப்ப முடியாது",
    ],
}


def says(text: str, proposal: str) -> str:
    return answer(text, classify(text, conversation_language="hinglish"), proposal)


@pytest.mark.parametrize("proposal, text", [(p, t) for p, xs in YES.items() for t in xs])
def test_a_plain_yes(proposal, text):
    assert says(text, proposal) == "consent"


@pytest.mark.parametrize("proposal, text", [(p, t) for p, xs in NO_YES.items() for t in xs])
def test_what_only_looks_like_one(proposal, text):
    assert says(text, proposal) != "consent"


@pytest.mark.parametrize("proposal, text", [
    ("rto", "yes, book it"), ("rto", "haan, book kar do"), ("rto", "हाँ, जल्दी चाहिए"), ("rto", "yes, I need it urgently"), ("rto", "haan, mummy le lengi"),
    ("rto", "சரி, புக் பண்ணுங்க"), ("rto", "ஆமா, சீக்கிரம் வேணும்"), ("prepaid", "yes, schedule the visit"), ("prepaid", "haan, slot book kar do"),
    ("reattempt", "yes, no cash at home, UPI works"), ("reattempt", "ஆமா, தப்பா ஆர்டர் பண்ணிட்டேன்"), ("reattempt", "haan, galti se order ho gaya tha")])
def test_a_reason_for_another_action_is_no_yes(proposal, text):
    assert says(text, proposal) != "consent"


@pytest.mark.parametrize("text", ["I'm sure", "book kar do mera cab", "haan, fix kar do mera phone", "yes, I'm sure, but not tomorrow", "yes, I'm sure?",
                                  "no, I'm sure", "haan, book kar do agar time ho", "yes, book it unless it rains", "yes, positive reviews only"])
@pytest.mark.parametrize("proposal", ["reattempt", "rto", "prepaid"])
def test_nothing_may_follow_the_reason(proposal, text):
    assert says(text, proposal) != "consent"
