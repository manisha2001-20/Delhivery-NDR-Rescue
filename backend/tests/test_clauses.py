"""Clause-level reading (agents/clauses.py): a yes may be explained, and nothing in the explanation may take it back.

The grid puts a yes that names each action in front of endings that withdraw, delay, question or change it."""
import itertools
from datetime import date

import pytest

from app.agents.clauses import picks, rejects
from app.agents.consent import answer, confirms
from app.agents.nlu_rules import classify

TODAY = date(2026, 12, 22)
YES = {
    "rto": {"en": ["yes send it back", "ok return it", "sure, cancel it"], "hinglish": ["haan wapas kar do", "ji cancel kar do"],
            "hi": ["हाँ वापस भेज दो", "जी रद्द कर दीजिए"], "ta": ["சரி திருப்பி அனுப்புங்க", "ஆமா கேன்சல் பண்ணுங்க"]},
    "prepaid": {"en": ["yes send the link", "ok switch it to online"], "hinglish": ["haan link bhej do", "theek hai online kar do"],
                "hi": ["हाँ लिंक भेज दो", "जी ऑनलाइन कर दीजिए"], "ta": ["சரி லிங்க் அனுப்புங்க", "ஆமா ஆன்லைன் பண்ணுங்க"]},
    "reattempt": {"en": ["yes send it", "ok please send it"], "hinglish": ["haan bhej do", "ji bhejiye"], "hi": ["हाँ भेज दो", "जी भेज दीजिए"], "ta": ["சரி கொண்டு வாங்க", "ஆமா அனுப்புங்க"]},
}
TAKEN_BACK = {
    "en": ["just kidding", "wait", "actually hold on", "not now", "after my exam", "if the price drops", "once my wife agrees", "my father will decide", "or maybe keep it",
           "said nobody ever", "that is what my son told me", "no no no", "why did you ask", "what happens next", "I think", "I guess", "the other order", "a different parcel", "the wrong one",
           "tomorrow", "next week", "only half of it", "let me check", "I should ask my mother", "give me a discount", "I want my refund", "you frauds", "I never agreed", "I have no money",
           "call me first", "stop messaging me", "deliver it on friday", "but slowly", "until I say so", "unless it is free", "it depends", "I would say", "you must be joking", "pay by cash", "still thinking",
           "I didn't mean that", "forget it, don't", "my address is new", "who are you", "how much is it", "as if", "I wonder", "without the box", "none of this is right"],
    "hinglish": ["mazak kar raha hoon", "ruko", "abhi nahi", "exam ke baad", "agar bhai bole", "pehle papa se baat", "lekin soch raha hoon", "kisne bola", "kya hoga", "kyun", "dusra wala", "galat parcel", "kal", "shayad",
                 "refund chahiye", "paise nahi hai", "message band karo", "mat karna", "phir batata hoon", "jab time ho", "sirf ek", "ya rakh lu", "bhai se puchna padega", "cash dunga", "warna rehne do"],
    "hi": ["मज़ाक कर रहा हूँ", "रुको", "अभी नहीं", "परीक्षा के बाद", "अगर भाई बोले", "पहले पापा से पूछूँगा", "लेकिन सोच रहा हूँ", "किसने कहा", "क्या होगा", "क्यों", "दूसरा वाला", "गलत पार्सल", "कल", "शायद", "पैसे नहीं हैं", "मत करना", "फिर बताता हूँ",
           "जब समय हो", "सिर्फ एक", "या रख लूँ"],
    "ta": ["சும்மா சொன்னேன்", "பொறுங்க", "இப்ப வேண்டாம்", "பரீட்சை முடிஞ்ச பிறகு", "அண்ணன் சொன்னா", "ஆனா யோசிக்கிறேன்", "யார் சொன்னது", "என்ன ஆகும்", "ஏன்", "வேற பார்சல்", "தப்பான பார்சல்", "நாளைக்கு", "ஒருவேளை", "காசு இல்ல", "பண்ணாதீங்க",
           "அப்புறம் சொல்றேன்", "மட்டும் ஒண்ணு", "அப்பா கிட்ட கேட்டு சொல்றேன்", "அவர் வந்தா", "நேரம் கிடைச்சா"],
}
GRID = [(p, f"{y}{sep}{e}") for p, by in YES.items() for lang, ys in by.items() for y, e, sep in itertools.product(ys, TAKEN_BACK[lang], (", ", ". ", " "))]


def test_the_grid_is_large():
    assert len(GRID) > 2000


@pytest.mark.parametrize("proposal", list(YES))
def test_no_yes_survives_an_ending_that_takes_it_back(proposal):
    assert [t for p, t in GRID if p == proposal and confirms(t, proposal)] == []


@pytest.mark.parametrize("proposal", list(YES))
def test_a_yes_that_names_one_action_never_confirms_another(proposal):
    reason = {"en": "my brother got one", "hinglish": "bhai le aaya", "hi": "भाई ले आया", "ta": "அண்ணன் வாங்கிட்டான்"}
    own = [y for ys in YES[proposal].values() for y in ys]
    others = [(p, f"{y}, {reason[lg]}") for p, by in YES.items() if p != proposal for lg, ys in by.items() for y in ys]
    # "yes send it" names no return and no payment; all three directions must hold
    assert own and [(p, t) for p, t in others if confirms(t, proposal)] == []


@pytest.mark.parametrize("text,proposal", [
    ("yes please return it, my cousin gifted me the same model", "rto"), ("ok cancel it, the wedding is over", "rto"), ("haan wapas kar do, size chhota hai", "rto"),
    ("जी वापस भेज दीजिए, घर में एक रखा है", "rto"), ("சரி திருப்பி அனுப்புங்க, வீட்டுல ஒண்ணு இருக்கு", "rto"),
    ("yes, my grandmother will be home", "reattempt"), ("ok, the guard will receive it", "reattempt"), ("haan, mummy ghar pe rahegi", "reattempt"), ("हाँ, दादी घर पर रहेंगी", "reattempt"),
    ("sure, my daughter will pay", "prepaid"), ("haan link bhej do, bhai kar dega", "prepaid"),
])
def test_a_yes_with_an_explanation(text, proposal):
    assert confirms(text, proposal)


@pytest.mark.parametrize("text,proposal", [
    ("yes, my cousin gifted me the same model", "prepaid"), ("ok, my grandmother will be home", "rto"), ("haan, mummy ghar pe rahegi", "prepaid"),
    ("sure, my daughter will pay", "rto"), ("yes, the weather is lovely", "rto"), ("ok, I work in a bank", "rto"), ("fine, be like that", "reattempt"), ("perfect, you people are great", "prepaid"), ("yes, you always do this", "reattempt"), ("haan, gaana sun raha hoon", "reattempt"),
])
def test_an_unnamed_yes_needs_a_reason_for_this_action(text, proposal):
    assert not confirms(text, proposal)


def says(text, proposal, lang="en"):
    return answer(text, classify(text, today=TODAY, conversation_language=lang), proposal)


@pytest.mark.parametrize("text,proposal,want", [
    ("don't send it", "rto", "no"), ("please don't ship it to them", "rto", "no"), ("wapas mat bhejo", "rto", "keep_order"), ("who told you that", "rto", "no"),
    ("don't send it, come on friday evening", "rto", "reattempt"), ("that day is not possible", "reattempt", "no"), ("us din main nahi hoon", "reattempt", "no"),
    ("अन्य बात छोड़ो, उस दिन घर पर कोई नहीं", "reattempt", "no"), ("அந்த நாள் முடியாது", "reattempt", "no"), ("I pay once it is in my hands", "prepaid", "no"), ("लिंक मत भेजो", "prepaid", "no"),
    ("my son will be back soon, I'll ask and let you know", "prepaid", "unclear"),
])
def test_the_proposed_action_is_turned_down(text, proposal, want):
    got = says(text, proposal)
    assert got == want or {got, want} == {"no", "keep_order"}


def test_dont_send_it_cancel_it_agrees_to_the_return():
    assert not rejects("don't send it again, cancel it", "rto")


@pytest.mark.parametrize("text,want", [
    ("the first one, I have upi", 1), ("option 2 please", 2), ("ok the second one. I am on leave", 2), ("pehla wala kar do, cash nahi rakhta", 1), ("दूसरा वाला, मैं घर पर हूँ", 2), ("முதல் ஆப்ஷன் தான்", 1),
    ("not the first one", None), ("the first or the second?", None), ("first floor", None), ("the first day I am away", None), ("second attempt already", None), ("the first time he came I was out", None),
])
def test_choosing_between_two_offers(text, want):
    from app.agents import intent_patterns as ip
    assert (ip.picks(text) or picks(text)) == want


@pytest.mark.parametrize("text,lang", [
    ("the lift was broken, he did not climb to the 6th floor. come tomorrow evening", "en"), ("road band tha, kal shaam ko aana", "hinglish"),
    ("घर के पास जाम था, कल सुबह आ जाना", "hi"), ("ரோடு அடைச்சிருந்தாங்க, நாளைக்கு மாலை கொண்டு வாங்க", "ta"),
])
def test_a_place_word_in_a_story_is_not_an_address(text, lang):
    assert classify(text, today=TODAY, conversation_language=lang).intent == "reattempt"


@pytest.mark.parametrize("text", ["Flat 9, Lotus Towers, Baner, come tomorrow evening", "address is wrong, it is near the temple", "house 14, 3rd cross road, 560001 deliver tomorrow morning"])
def test_details_still_make_an_address(text):
    assert classify(text, today=TODAY).intent == "address"


@pytest.mark.parametrize("text,lang", [
    ("lose my number", "en"), ("don't want to hear from you again", "en"), ("mere number pe aur msg mat bhejna", "hinglish"), ("messages se tang mat karo", "hinglish"),
    ("ye alerts nahi chahiye", "hinglish"), ("मेरे नंबर पर कुछ मत भेजिए", "hi"), ("पीछा छोड़ दो मेरा", "hi"), ("இந்த நம்பருக்கு இனி அனுப்பாதீங்க", "ta"), ("என்னை விட்டுடுங்க", "ta"),
])
def test_opt_out_without_the_word_stop(text, lang):
    assert classify(text, today=TODAY, conversation_language=lang).intent == "opt_out"


@pytest.mark.parametrize("text,lang", [
    ("I lost my number slip", "en"), ("I want to hear from you soon", "en"), ("don't send it to this number, use my new number", "en"), ("is number pe call kar lena", "hinglish"),
    ("parcel mat bhejo", "hinglish"), ("dog ko tang mat karna, kal aana", "hinglish"), ("मेरे नंबर पर कॉल कीजिए", "hi"), ("இந்த நம்பருக்கு கூப்பிடுங்க", "ta"), ("I didn't get any updates", "en"), ("parcel gate pe chhod do", "hinglish"),
])
def test_not_an_opt_out(text, lang):
    assert classify(text, today=TODAY, conversation_language=lang).intent != "opt_out"


@pytest.mark.parametrize("text,lang", [("I never cancelled it", "en"), ("maine cancel nahi kiya", "hinglish"), ("मैंने कैंसल नहीं किया", "hi"), ("நான் கேன்சல் பண்ணவே இல்ல", "ta")])
def test_i_never_cancelled_keeps_the_order(text, lang):
    assert classify(text, today=TODAY, conversation_language=lang).intent == "keep_order"
