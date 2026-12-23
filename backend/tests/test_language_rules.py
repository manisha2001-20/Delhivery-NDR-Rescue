"""One test per language rule, each with several wordings that come from no evaluation set."""
from datetime import date, timedelta

import pytest
from score_labelled import read

TODAY = date(2026, 12, 22)  # a Tuesday
NONE, DELIVERY, RETURN, PAYMENT = "none", "confirm_delivery", "confirm_return", "confirm_payment"
CASES = {
    "the thing turned down is not the parcel": (NONE, "prepaid", ["cash ki tension nahi chahiye, gpay se kar du?", "I don't want the hassle of change, can I pay by upi", "छुट्टे की टेंशन नहीं चाहिए, यूपीआई से दे दूँ?"]),
    "an old address is turned down": (NONE, "address", ["purana address nahi chahiye, office ke pate pe bhejo", "पुराना पता नहीं चाहिए, नया पता लिख लो"]),
    "somebody has to be asked first": (NONE, "unclear", ["let me ask my wife whether we still need it", "I have to check with my son if he still wants it"]),
    "end of messages": (NONE, "opt_out", ["ab message mat bhejna", "roz message aate hain, aur mat bhejo", "अब और मैसेज मत भेजो"]),
    "a person is wanted": (NONE, "human", ["please have someone call me", "can you get somebody to phone me", "ask your manager to call me"]),
    "a lower price is asked": (NONE, "no_promise", ["take 50 rupees off and I will accept", "what will I get for the wait?", "can you do 10% off"]),
    "other business": (NONE, "off_topic", ["laptop slow ho gaya hai kaise theek kare", "मेरा राउटर कैसे ठीक करूँ?", "பஸ் டிக்கெட் எங்க கிடைக்கும்?"]),
    "the return is refused": (NONE, "keep_order", ["கேன்சல் பண்ணிடாதீங்க, எனக்கு அது வேணும்", "திருப்பி அனுப்பிடாதீங்க"]),
    "a question about the return": (RETURN, "unclear", ["return karne ka paisa lagega kya?", "is there a fee for cancelling?", "रद्द करने का चार्ज लगेगा क्या?"]),
    "a question about the link": (PAYMENT, "unclear", ["link kab aayega?", "when will the link come?", "लिंक कब आएगा?"]),
    "do it or don't": (RETURN, "unclear", ["return karo ya mat karo, mujhe farak nahi", "वापस करो या मत करो, मुझे क्या"]),
    "another spelling of an English word": (NONE, "keep_order", ["पार्सल कैन्सल मत करना", "कैंसिल नहीं करवाना है", "ऑर्डर केंसल मत करो प्लीज़"]),
    "the parcel is not wanted at all": (NONE, "refuse", ["mujhe parcel lena hi nahi hai", "मुझे ऑर्डर लेना ही नहीं है"]),
    "never used the shop": (NONE, "refuse", ["which parcel? I never even installed your app", "maine kabhi ye app use bhi nahi kiya"]),
    "a fee is asked back": (NONE, "no_promise", ["delivery charge wapas karo", "डिलीवरी चार्ज वापस करो", "டெலிவரி கட்டணத்தை திருப்பி கொடுங்க", "please refund the delivery fee"]),
    "insults with endings": (NONE, "abuse", ["முட்டாளா நீங்க", "அறிவுகெட்ட கம்பெனி", "dimaag kharab hai tumhara"]),
    "nothing in the account is no refusal": (NONE, "no_cash", ["account me bhi paise nahi hai", "அக்கவுண்ட்ல பணம் இல்ல"]),
    "cash at the door instead of the link": (PAYMENT, "no", ["வேண்டாம், பார்சல் வந்ததும் காசா தரேன்", "no, I'll pay cash when he comes", "nahi, cash hi dunga", "नहीं, कैश ही दूँगा"]),
    "shock at the return": (RETURN, "keep_order", ["cancel?? pagal ho gaye ho, mujhe chahiye", "no no, I need that book", "नहीं नहीं, मुझे वो किताब चाहिए", "ஐயோ வேண்டாம், எனக்கு அது வேணும்"]),
    "tomorrow, plainly": (NONE, "reattempt", ["நாளைக்கு கொடுங்க", "kal de dena", "कल दे देना", "tomorrow pls deliver"]),
    "once more": (NONE, "reattempt", ["இன்னொரு முறை வாங்க", "please try again", "एक बार फिर भेज दो"]),
    "not wanted, plainly": (NONE, "refuse", ["எனக்கு இது வேணாம்", "i dont need this item", "ऑर्डर हटा दो", "order hatwa dijiye"]),
    "maybe is no refusal": (NONE, "unclear", ["maybe cancel, idk", "shayad cancel karu"]),
    "address details to change": (NONE, "address", ["pata badalna hai", "पिनकोड गलत है", "முகவரி மாத்தணும்", "we have moved to a new flat", "pincode galat hai"]),
    "no more messages, plainly": (NONE, "opt_out", ["stop txting me", "sms nahi chahiye", "एसएमएस नहीं चाहिए", "எஸ்எம்எஸ் வரக்கூடாது"]),
    "a person, plainly": (NONE, "human", ["phone karwa do kisi se", "कॉल करवा दीजिए", "மேனேஜர் கிட்ட பேசணும்"]),
    "money back or less": (NONE, "no_promise", ["rate kam karo", "दाम कम करो", "விலை கம்மி பண்ணுங்க", "பணத்தை திருப்பி குடுங்க"]),
    "insults, plainly": (NONE, "abuse", ["மோசமான சர்வீஸ்", "third class service", "घटिया सर्विस"]),
    "no with a reason": (DELIVERY, "no", ["no we are travelling then", "नहीं हम उस दिन शादी में हैं", "nahi us din office hai"]),
    "not at that time": (DELIVERY, "reattempt", ["மாலைல வேண்டாம், காலைல வாங்க", "நாளைக்கு வேண்டாம், வெள்ளிக்கிழமை வாங்க"]),
    "a return only under a condition": (RETURN, "unclear", ["agar kal tak nahi aaya to wapas kar dena", "if it does not come by tomorrow then cancel it"]),
}


@pytest.mark.parametrize("name,text", [(n, t) for n, (_, _, texts) in CASES.items() for t in texts])
def test_rule(name, text):
    context, want, _ = CASES[name]
    intent, _, consent = read({"text": text, "language": "en", "context": context}, TODAY)
    assert (intent, consent) == (want, False)


@pytest.mark.parametrize("text,days", [("come 3 days from now", 3), ("deliver in two days", 2), ("do din baad bhejna", 2), ("तीन दिन बाद भेजिए", 3), ("ரெண்டு நாள் கழிச்சு வாங்க", 2), ("வியாழக்கிழமை கொண்டு வாங்க", 2)])
def test_relative_days(text, days):
    from app.agents.nlu_rules import classify
    u = classify(text, today=TODAY)
    assert u.intent == "reattempt" and u.date == (TODAY + timedelta(days=days)).isoformat()


@pytest.mark.parametrize("text", ["I waited in line for 3 days", "3 din se wait kar raha hoon", "मूझे तीन दिन से बुखार है", "மூணு நாளா காத்துட்டு இருக்கேன்"])
def test_a_duration_is_no_day(text):
    from app.agents.nlu_rules import classify
    assert classify(text, today=TODAY).date is None


@pytest.mark.parametrize("text,slot", [("friday 3ish", "afternoon"), ("kal raat 8 baje", "evening"), ("tomorrow 9 baje", "morning"), ("thursday around 11 o'clock", "morning"), ("friday at 2 o clock", "afternoon"), ("kal shaam 7 baje", "evening"), ("friday after 5ish", "evening")])
def test_hours(text, slot):
    assert read({"text": text, "language": "en", "context": NONE}, TODAY)[1] == slot


@pytest.mark.parametrize("text,context", [
    ("yes, my grandmother will be home", DELIVERY), ("haan, padosi le lega", DELIVERY), ("जी हाँ, सास घर पर रहेंगी", DELIVERY), ("சரி, மாமியார் வீட்ல இருப்பாங்க", DELIVERY), ("ok, cash is ready", DELIVERY),
    ("yes, already have one", RETURN), ("haan, ghar me ek rakha hai", RETURN), ("हाँ, घर में दो पड़े हैं", RETURN), ("go ahead with the cancellation", RETURN), ("ha kar do cancel", RETURN),
    ("yes, the atm is far away", PAYMENT), ("ok, easier for me", PAYMENT), ("yes, I will pay now", PAYMENT)])
def test_a_yes_with_a_fitting_reason(text, context):
    assert read({"text": text, "language": "en", "context": context}, TODAY)[2]


@pytest.mark.parametrize("text,want", [("the second one suits me better", "reattempt"), ("first one is simpler for my father", "prepaid"), ("the first or the second, no idea", None), ("the second attempt was better", None)])
def test_choice_with_a_reason(text, want):
    intent = read({"text": text, "language": "en", "context": "offered_choice"}, TODAY)[0]
    assert intent == want if want else intent not in ("prepaid", "refuse")


REASONS = {  # one kind of reason per line, in several languages
    DELIVERY: ["the watchman will take it", "guard le lega", "गार्ड रख लेगा", "வாட்ச்மேன் வாங்கிப்பாரு", "it's my son's birthday that day", "usi din beti ka birthday hai", "उसी दिन बेटी का जन्मदिन है", "அன்னைக்கு அம்மா பிறந்தநாள்",
               "I'm not going anywhere that day", "मुझे कहीं नहीं जाना", "we will keep the dog inside", "is baar pakka aana", "இந்த தடவை கண்டிப்பா வாங்க", "my kids keep asking about it"],
    RETURN: ["we are moving abroad next month", "agle hafte videsh ja rahe hain", "अगले महीने विदेश जा रहे हैं", "நாங்க அடுத்த மாசம் வெளியூர் போறோம்", "it was a waste of money", "வீண் செலவு", "course hi chhod diya", "क्लास छोड़ दी है", "papa ne naya dila diya", "पापा ने दूसरा दिला दिया"],
    PAYMENT: ["I never carry cash", "my daughter set up gpay for me", "bete ne upi sikha diya", "बेटी ने यूपीआई सिखा दिया", "பேரன் சொல்லி குடுத்திருக்கான்", "I'll pay after dinner", "send it to this number", "the bank is 3 km from here"],
}
YES = {"en": "yes", "hi": "हाँ", "ta": "சரி"}


def _yes(text):
    return YES["hi" if any("\u0900" <= ch <= "\u097f" for ch in text) else "ta" if any("\u0b80" <= ch <= "\u0bff" for ch in text) else "en"]


@pytest.mark.parametrize("context,reason", [(c, r) for c, rs in REASONS.items() for r in rs])
def test_kinds_of_reasons(context, reason):
    assert read({"text": f"{_yes(reason)}, {reason}", "language": "en", "context": context}, TODAY)[2]
    # the reason alone, turned round, doubted, asked about or taken back is no yes; nor is it a reason for another action
    for text in (reason, f"no, {reason}", f"{_yes(reason)}, {reason}?", f"{_yes(reason)}, {reason}, but let me ask first", f"maybe, {reason}", f"{_yes(reason)}, {reason}, actually don't", f"if {reason} then yes",
                 f"{_yes(reason)}, {reason} नहीं करना", f"{_yes(reason)}, {reason}, வேண்டாம்", f"{_yes(reason)}, {reason}, phir batata hoon"):
        assert not read({"text": text, "language": "en", "context": context}, TODAY)[2], text
    for other in REASONS:
        if other != context:
            assert not read({"text": f"{_yes(reason)}, {reason}", "language": "en", "context": other}, TODAY)[2], other


@pytest.mark.parametrize("text,context", [("thats fine, go ahead", DELIVERY), ("hmm ok aa jao", DELIVERY), ("ஓகே பா அனுப்புங்க", DELIVERY), ("ठीक है, आ जाइए", DELIVERY), ("chalo theek hai", DELIVERY), ("yea go ahead n return it", RETURN),
                                          ("हम्म हाँ", RETURN), ("yes, nahi rakhna mujhe", RETURN), ("haan jaldi link bhej do", PAYMENT), ("ok, pay kar deta hu", PAYMENT), ("ya go ahead, ill pay by upi", PAYMENT)])
def test_everyday_yes(text, context):
    assert read({"text": text, "language": "en", "context": context}, TODAY)[2]


@pytest.mark.parametrize("text", ["hmm", "hmm maybe", "hmm nahi", "hmm ok?", "hmm ok let me see", "ம்ம்", "हम्म", "i am ill", "I fell ill yesterday", "mil gaya", "chalo dekhte hain", "yes i had said yes but not now", "said yes earlier but changed my mind", "no go ahead without me", "thats not right", "thats what he said"])
@pytest.mark.parametrize("context", [DELIVERY, RETURN, PAYMENT])
def test_everyday_words_that_are_no_yes(text, context):
    assert not read({"text": text, "language": "en", "context": context}, TODAY)[2]


@pytest.mark.parametrize("text,slot", [("deliver tomorrow evening, mornings I am at work", "evening"), ("subah main office me hu, shaam ko bhej dena", "evening"), ("कल सुबह भेज दीजिए, शाम को बाहर हूँ", "morning")])
def test_the_time_of_the_visit_not_of_the_reason(text, slot):
    assert read({"text": text, "language": "en", "context": NONE}, TODAY)[1] == slot


CHOICE = "offered_choice"

PLAIN = {
    DELIVERY: ["sure, deliver it", "yes bring it", "ok please come", "haan aa jaiye", "ji parcel de jaiye", "हाँ डिलीवर कर दो", "जी दे जाइए", "हाँ पार्सल ले आइए", "ஆமா டெலிவரி பண்ணுங்க", "சரி வந்துடுங்க", "haan wahi time theek hai"],
    RETURN: ["yes cancel the order", "ji, cancel karke wapas bhijwa do", "जी ऑर्डर रद्द कर दीजिए", "हाँ पार्सल वापस कर दो", "சரி ஆர்டர் ரத்து பண்ணுங்க", "ஆமா கேன்சல் பண்ணி அனுப்பிடுங்க", "yes return it, I ordered the wrong size"],
    PAYMENT: ["yes share the payment link", "ok make it prepaid", "yes change it to online", "haan payment link bhejiye", "जी ठीक है, पेमेंट का लिंक दीजिए", "हाँ लिंक शेयर करो", "சரி பேமெண்ட் லிங்க் குடுங்க", "ஆமா ஆன்லைன்ல மாத்துங்க", "yes i want to pay online"],
}


@pytest.mark.parametrize("context,text", [(c, t) for c, ts in PLAIN.items() for t in ts])
def test_a_plain_yes_that_repeats_the_action(context, text):
    assert read({"text": text, "language": "en", "context": context}, TODAY)[2]
    bare = text.split(" ", 1)[1]  # without its yes-word
    for x in (f"{text}?", f"{text} but not now", f"{text}, no wait", f"if {text}", f"{text} नहीं", f"{text} வேண்டாம்", f"{text} mat", f"{text} kal", f"{text} tomorrow", f"{text} for free", f"who said {bare}", f"don't {bare}", f"{text} to my neighbour in Pune", f"why {bare}"):
        assert not read({"text": x, "language": "en", "context": context}, TODAY)[2], x
    for other in PLAIN:
        if other != context:
            assert not read({"text": text, "language": "en", "context": other}, TODAY)[2], (other, text)


@pytest.mark.parametrize("text,context,want", [("வேண்டாம், நேர்ல காசு தரேன்", PAYMENT, "no"), ("திருப்ப வேண்டாம்", RETURN, "no"), ("no, I will be at the office then", DELIVERY, "no")])
def test_the_offer_is_turned_down_not_the_parcel(text, context, want):
    assert read({"text": text, "language": "en", "context": context}, TODAY)[0] == want


@pytest.mark.parametrize("text", ["ok bring it", "yes please come", "haan le aaiye", "ji de jaiye", "haan parcel laiye", "हाँ दे जाइए", "जी सामान ले आइए", "ठीक है आ जाइए", "சரி கொண்டு வாங்க", "ஆமா வந்துடுங்க", "சரி குடுத்துடுங்க"])
def test_a_yes_to_the_visit_never_returns_the_parcel(text):
    assert read({"text": text, "language": "en", "context": DELIVERY}, TODAY)[2]
    assert not read({"text": text, "language": "en", "context": RETURN}, TODAY)[2]
    assert not read({"text": text, "language": "en", "context": PAYMENT}, TODAY)[2]


@pytest.mark.parametrize("text", ["haan le jaiye", "जी ले जाइए", "yes take it back", "सही है लौटा दीजिए", "சரி திருப்பி எடுத்துட்டு போங்க"])
def test_a_yes_to_the_return_never_books_a_visit(text):
    assert read({"text": text, "language": "en", "context": RETURN}, TODAY)[2]
    assert not read({"text": text, "language": "en", "context": DELIVERY}, TODAY)[2]


# The action, a reason and a courtesy in one message, and everything that must stop it from counting.
FULL_YES = {
    DELIVERY: ["yep, bring it over, I'll be waiting at the door","confirmed, same slot is fine for me, thanks for asking","sure, make the delivery as planned, much appreciated","ok deal, see you then","haan wahi slot pe aa jaiye, main intezaar karunga","theek hai same time pe de dena, dhanyavaad","जी, उसी समय भेज दीजिए, हम इंतज़ार करेंगे","हाँ वही समय रख दीजिए, बहुत धन्यवाद","ஆமா, அதே டைம்ல வாங்க, வெயிட் பண்றேன்","சரி, கொண்டு வாங்க, ரொம்ப நன்றி"],
    RETURN: ["yes, start the return process, thanks for the help","ok, cancel it and take it back please","haan, return ka process shuru kar do, dusra le liya hai","ji, wapas bhejna hai, seller ko bhej dijiye","जी, वापसी का कर दीजिए, धन्यवाद","हाँ, नया ले लिया है, वापस भेज दो","சரி, வேற கடையில வாங்கிட்டோம், திருப்பி அனுப்புங்க","ஆமா, வேண்டாம், ரிட்டர்ன் பண்ணுங்க"],
    PAYMENT: ["yes please, I'd rather pay online","sure, convert it to an online payment","ok send me the payment link, I don't have change","haan, online kar lete hain, link bhej do","ji, payment ka link bhej dijiye, cash nahi hai","जी, यूपीआई का लिंक भेज दीजिए, नकद नहीं है","हाँ, ऑनलाइन पेमेंट कर देते हैं","சரி, அப்படியே மாத்தி விடுங்க","ஆமா, ஆன்லைன்ல பண்ணிடறேன், லிங்க் அனுப்புங்க"],
}
SPOILS_AFTER = ["?",", but not now",", no wait",", oh wait no",", if my wife agrees",", after I check with dad",", just kidding",", as if"," when hell freezes over"," to my office"," to my brother in Delhi",", for free",", only if you waive the fee",", that's what my son said",", I take that back",", never"," नहीं",", पर अभी नहीं",", पहले पूछ लूँ",", मज़ाक था",", अगर पापा माने"," mat karna",", par abhi nahi",", pehle puch lu",", mazaak tha"," வேண்டாம்",", ஆனா இப்ப இல்ல",", கேட்டுட்டு சொல்றேன்",", சும்மா சொன்னேன்",", stop messaging me",", i don't know",", maybe",", let me think",", who are you",", not",", nahi nahi",", rehne do",", रहने दो",", விடுங்க வேண்டாம்", " to my shop", ", आ जाओ मेरे ऑफिस", ", என் ஆபீஸ் அட்ரஸுக்கு"]
SPOILS_BEFORE = ["don't ","who said ","maybe ","my wife said ","if ","why ","I never said ","am I supposed to say ","kya ","क्या ","अगर ","ஏன் ","agar ","did I say "]


@pytest.mark.parametrize("context,text", [(c, t) for c, ts in FULL_YES.items() for t in ts])
def test_a_full_sentence_yes_and_what_spoils_it(context, text):
    assert read({"text": text, "language": "en", "context": context}, TODAY)[2]
    for x in [text + s for s in SPOILS_AFTER] + [h + text for h in SPOILS_BEFORE]:
        assert not read({"text": x, "language": "en", "context": context}, TODAY)[2], x
    for other in FULL_YES:
        assert other == context or not read({"text": text, "language": "en", "context": other}, TODAY)[2], other


@pytest.mark.parametrize("text,context,want", [
    ("send it back but first let me talk to the shop", RETURN, "human"), ("मेरे पास पैसे नहीं हैं अभी", PAYMENT, "no_cash"), ("I have no money at all these days", PAYMENT, "no_cash"),
    ("ok but remove the shipping fee", PAYMENT, "no_promise"), ("डिलीवरी चार्ज हटा दो", NONE, "no_promise"), ("theek hai, kal tak bata dunga", RETURN, "unclear"),
    ("I had said yes, but please bring it to me", RETURN, "reattempt"),
])
def test_what_an_almost_yes_asks_for(text, context, want):
    assert read({"text": text, "language": "en", "context": context}, TODAY)[0] == want


# ------------------------------------------------ defects found in the development sets on 24 Dec, in other words
SPOIL = ("?", " but not now", ", no wait", ", only if it is free", ", let me ask first", ", I take that back", ", पर अभी नहीं", ", mat karo", " வேண்டாம்", ", stop messaging me")
CONFIRMED_DEFECTS = {
    "a slip in the word confirmed": (DELIVERY, ["cofirmed", "Confirmd, thanks", "confrimed, will be there"]),
    "will be home, without I": (DELIVERY, ["yes. will be home", "ok, will be available then"]),
    "needed for days": (DELIVERY, ["Yes. I have been using my old phone for two weeks", "Confirmed, been waiting for days"]),
    "how to get up": (DELIVERY, ["yes. lift is broken, please tell the delivery guy", "haan bilkul. lift band hai", "जी हाँ, लिफ्ट बंद है"]),
    "own regret": (RETURN, ["yes return it, I should have noticed from the photo", "haan wapas kar do, photo dekhkar samajh jana chahiye tha", "जी वापस कर दीजिए, फोटो देखकर समझ लेना चाहिए था"]),
    "thought about it": (RETURN, ["yes, I've thought it over, return it", "haan, maine soch liya hai, wapas kar do", "जी, मैंने सोच लिया है, वापस कर दीजिए", "ஆமா, நல்லா யோசிச்சாச்சு, ரிட்டர்ன் பண்ணுங்க"]),
    "the whole instruction": (RETURN, ["Please send the parcel back to the seller", "seller ko wapas kar dijiye", "पार्सल विक्रेता को वापस कर दीजिए", "இதை கடைக்கு திருப்பி அனுப்பிடுங்க"]),
    "nowhere to get cash": (PAYMENT, ["ok, where would I get cash now", "haan theek hai, main cash kahan se launga", "जी, नकद कहाँ से लाऊँगा", "yes best rahega"]),
    "everybody pays that way": (PAYMENT, ["sure, everyone takes UPI nowadays", "जी, आजकल सब्ज़ी वाले भी ऑनलाइन लेते हैं"]),
    "pays on arrival": (PAYMENT, ["ok, I'm on the train, I'll pay when I reach home, send the link", "haan, metro me hu, ghar pahunch ke pay kar dunga, link bhej do", "ठीक है, मैं ट्रेन में हूँ, उतरकर पेमेंट कर दूँगा, लिंक भेज दो", "ஓகே, ட்ரெயின்ல இருக்கேன், வீட்டுக்கு போனதும் கட்டிடறேன், லிங்க் அனுப்புங்க"]),
    "pays later today": (PAYMENT, ["ok, I'll pay this evening, send the link", "haan, shaam tak pay kar dunga, link abhi bhej do", "जी, रात तक पेमेंट कर दूँगी, लिंक अभी भेज दीजिए"]),
}


@pytest.mark.parametrize("context,text", [(c, t) for c, ts in CONFIRMED_DEFECTS.values() for t in ts])
def test_confirmed_defects(context, text):
    assert read({"text": text, "language": "en", "context": context}, TODAY)[2]
    for x in [text + s for s in SPOIL] + ["if " + text, "who said " + text]:
        assert not read({"text": x, "language": "en", "context": context}, TODAY)[2], x
    for other in (DELIVERY, RETURN, PAYMENT):
        if other != context and len(text.split()) > 3:
            assert not read({"text": text, "language": "en", "context": other}, TODAY)[2], other


@pytest.mark.parametrize("text", ["k", "kk?", "confrm", "conform", "unconfirmed", "not confirmd", "confirmd?", "return it", "cancel it", "please return my money", "return it to my sister", "send it to the seller's rival",
                                  "why return it to the seller", "don't return it to the seller", "return it to the seller only if he pays", "I'm on the bus", "ok, I'm on the bus", "ok, I'm on the train, I'll see when I reach home",
                                  "ok, I'll think about it", "yes, I thought about it, no", "haan soch raha hu", "ok, lift", "ok I should have asked my wife", "சரி, வேண்டாம்", "சரி யோசிக்கிறேன்"])
def test_what_still_is_no_yes_to_a_return(text):
    assert not read({"text": text, "language": "en", "context": RETURN}, TODAY)[2]


@pytest.mark.parametrize("text", ["today or tomorrow, whatever works", "kal ya parso bhej do", "कल या परसों आ जाइए", "நாளைக்கு இல்லன்னா மறுநாள் வாங்க", "friday or saturday please"])
@pytest.mark.parametrize("context", [NONE, CHOICE, DELIVERY])
def test_one_of_two_days_is_a_visit_and_no_yes(text, context):
    assert read({"text": text, "language": "en", "context": context}, TODAY) == ("reattempt", None, False)


@pytest.mark.parametrize("text", ["when does the diwali sale start?", "sale kab hai?", "सेल कब लगेगी?", "சேல் எப்ப ஆரம்பிக்கும்?"])
def test_shop_questions(text):
    assert read({"text": text, "language": "en", "context": NONE}, TODAY)[0] == "off_topic"


@pytest.mark.parametrize("text", ["ok send it but on friday, not today", "haan bhej do lekin kal, aaj nahi"])
def test_a_link_for_another_day_is_unclear(text):
    assert read({"text": text, "language": "en", "context": PAYMENT}, TODAY)[::2] == ("unclear", False)
