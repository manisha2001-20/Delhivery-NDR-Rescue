"""Every customer-facing sentence the agent can send, in four languages.

Replies are templates rather than free LLM text so that nothing the brand has not
approved (refunds, discounts, free delivery, delivery guarantees) can ever be said.
Hindi and Tamil are written in native script; Hinglish in Roman script.
"""
from __future__ import annotations

import re
from datetime import date
from functools import lru_cache

LANGS = ("en", "hi", "hinglish", "ta")
TONES = ("friendly", "formal")

WEEKDAY = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hinglish": ["Somvar", "Mangalvar", "Budhvar", "Guruvar", "Shukravar", "Shanivar", "Ravivar"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"],
}
MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
RELATIVE = {
    "en": ["today", "tomorrow", "day after tomorrow"],
    "hinglish": ["aaj", "kal", "parso"],
    "hi": ["आज", "कल", "परसों"],
    "ta": ["இன்று", "நாளை", "நாளை மறுநாள்"],
}
SLOT = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}


def lang_or_default(lang: str | None) -> str:
    return lang if lang in LANGS else "en"


def reply_language(lang: str | None, supported: list[str]) -> str:
    """The language a brand answers in: the customer's if the brand supports it, else English, else the brand's first one."""
    lang = lang_or_default(lang)
    return lang if not supported or lang in supported else "en" if "en" in supported else supported[0]


def date_label(d: date, today: date, lang: str, relative: bool = True) -> str:
    lang = lang_or_default(lang)
    rel = (d - today).days
    core = f"{WEEKDAY[lang][d.weekday()]} {d.day} {MONTH[d.month - 1]}"
    if relative and 0 <= rel <= 2:
        return f"{RELATIVE[lang][rel]} ({core})"
    return core


def slot_label(slot: str, lang: str) -> str:
    return SLOT[lang_or_default(lang)].get(slot, slot)


T: dict[str, dict[str, str]] = {
    # ---------------------------------------------------------- openers by NDR reason
    "open_CUSTOMER_NOT_REACHABLE": {
        "en": "Hi {name}, this is {brand} delivery support. Our courier tried to deliver your {item} but couldn't reach you. When should we try again? You can pick a day ({days}) and a slot: morning, afternoon or evening.",
        "hinglish": "Namaste {name}, main {brand} delivery support se baat kar raha hoon. Courier aapka {item} deliver karne aaya tha par aapse baat nahi ho payi. Dobara kab bhejein? Din ({days}) aur time batayein: subah, dopahar ya shaam.",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। कूरियर आपका {item} देने आया था, पर आपसे संपर्क नहीं हो पाया। दोबारा कब भेजें? दिन ({days}) और समय बताइए: सुबह, दोपहर या शाम।",
        "ta": "வணக்கம் {name}, இது {brand} டெலிவரி உதவி. உங்கள் {item} டெலிவரி செய்ய வந்தபோது உங்களைத் தொடர்பு கொள்ள முடியவில்லை. மீண்டும் எப்போது கொண்டு வரலாம்? நாள் ({days}) மற்றும் நேரம் சொல்லுங்கள்: காலை, மதியம் அல்லது மாலை.",
    },
    "open_FUTURE_DELIVERY_REQUESTED": {
        "en": "Hi {name}, this is {brand} delivery support. You asked our courier to come later for your {item}. Which day ({days}) and slot (morning, afternoon or evening) suits you?",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Aapne courier ko {item} baad mein laane ko kaha tha. Kaunsa din ({days}) aur time (subah, dopahar ya shaam) theek rahega?",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। आपने कूरियर को {item} बाद में लाने को कहा था। कौन सा दिन ({days}) और समय (सुबह, दोपहर या शाम) ठीक रहेगा?",
        "ta": "வணக்கம் {name}, இது {brand} டெலிவரி உதவி. உங்கள் {item} பிறகு கொண்டு வரச் சொன்னீர்கள். எந்த நாள் ({days}) மற்றும் நேரம் (காலை, மதியம் அல்லது மாலை) உங்களுக்கு வசதி?",
    },
    "open_ADDRESS_ISSUE": {
        "en": "Hi {name}, this is {brand} delivery support. Our courier couldn't find your address for your {item}. Please send your full address with house/flat number, a nearby landmark and the 6-digit pincode.",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Courier ko aapke {item} ke liye address nahi mila. Kripya poora address bhejein: ghar/flat number, paas ka landmark aur 6-digit pincode.",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। कूरियर को आपके {item} के लिए पता नहीं मिला। कृपया पूरा पता भेजें: मकान/फ्लैट नंबर, पास का लैंडमार्क और 6 अंकों का पिनकोड।",
        "ta": "வணக்கம் {name}, இது {brand} டெலிவரி உதவி. உங்கள் {item} டெலிவரிக்கு முகவரியைக் கண்டுபிடிக்க முடியவில்லை. வீடு/பிளாட் எண், அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க பின்கோடுடன் முழு முகவரியை அனுப்புங்கள்.",
    },
    "open_COD_NOT_READY": {
        "en": "Hi {name}, this is {brand} delivery support. Our courier came with your {item} (cash on delivery, Rs {amount}) but the payment wasn't ready. Would you like to pay online instead, or should we come again on another day?",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Courier aapka {item} (COD, Rs {amount}) lekar aaya tha par payment ready nahi tha. Kya aap online pay karna chahenge, ya hum kisi aur din dobara aayein?",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। कूरियर आपका {item} (कैश ऑन डिलीवरी, ₹{amount}) लेकर आया था पर भुगतान तैयार नहीं था। क्या आप ऑनलाइन भुगतान करना चाहेंगे, या हम किसी और दिन दोबारा आएँ?",
        "ta": "வணக்கம் {name}, இது {brand} டெலிவரி உதவி. உங்கள் {item} (கேஷ் ஆன் டெலிவரி, ₹{amount}) கொண்டு வந்தபோது பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்த விரும்புகிறீர்களா, அல்லது வேறு நாளில் மீண்டும் வரலாமா?",
    },
    # for a brand that has switched off what the usual question of this reason asks for
    "open_limited": {
        "en": "Hi {name}, this is {brand} delivery support. Your {item} could not be delivered. I can help with: {options}. What would you like?",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Aapka {item} deliver nahi ho paya. Main in mein madad kar sakta hoon: {options}. Aap kya chahenge?",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। आपका {item} डिलीवर नहीं हो पाया। मैं इनमें मदद कर सकता हूँ: {options}। आप क्या चाहेंगे?",
        "ta": "வணக்கம் {name}, இது {brand} டெலிவரி உதவி. உங்கள் {item} டெலிவரி செய்ய முடியவில்லை. இவற்றில் உதவ முடியும்: {options}. எது வேண்டும்?",
    },
    "open_desk_only": {
        "en": "Hi {name}, this is {brand} delivery support. Your {item} could not be delivered. A member of our delivery team will help you here.",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Aapka {item} deliver nahi ho paya. Hamari delivery team yahan aapki madad karegi.",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। आपका {item} डिलीवर नहीं हो पाया। हमारी डिलीवरी टीम यहाँ आपकी मदद करेगी।",
        "ta": "வணக்கம் {name}, இது {brand} டெலிவரி உதவி. உங்கள் {item} டெலிவரி செய்ய முடியவில்லை. எங்கள் டெலிவரி குழு இங்கே உங்களுக்கு உதவும்.",
    },
    # for a brand that does not offer online payment
    "open_COD_NOT_READY_cash_only": {
        "en": "Hi {name}, this is {brand} delivery support. Our courier came with your {item} (cash on delivery, Rs {amount}) but the payment wasn't ready. When should we come again? You can pick a day ({days}) and a slot: morning, afternoon or evening.",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Courier aapka {item} (COD, Rs {amount}) lekar aaya tha par payment ready nahi tha. Hum dobara kab aayein? Din ({days}) aur time batayein: subah, dopahar ya shaam.",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। कूरियर आपका {item} (कैश ऑन डिलीवरी, ₹{amount}) लेकर आया था, पर भुगतान तैयार नहीं था। हम दोबारा कब आएँ? दिन ({days}) और समय बताएँ: सुबह, दोपहर या शाम।",
        "ta": "வணக்கம் {name}, இது {brand} டெலிவரி உதவி. உங்கள் {item} (கேஷ் ஆன் டெலிவரி, ₹{amount}) கொண்டு வந்தபோது பணம் தயாராக இல்லை. மீண்டும் எப்போது வரலாம்? நாள் ({days}) மற்றும் நேரம் சொல்லுங்கள்: காலை, மதியம் அல்லது மாலை.",
    },
    "open_CUSTOMER_REFUSED": {
        "en": "Hi {name}, this is {brand} delivery support. Our courier noted that the delivery of your {item} was refused. Could you tell us what happened? If you still want it, we can arrange another attempt.",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Courier ne bataya ki aapne {item} ki delivery mana kar di. Kya hua tha, batayenge? Agar aapko abhi bhi chahiye toh hum dobara bhej sakte hain.",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। कूरियर के अनुसार आपने {item} की डिलीवरी लेने से मना किया। क्या हुआ था, बताएँगे? अगर अब भी चाहिए तो हम दोबारा भेज सकते हैं।",
        "ta": "வணக்கம் {name}, இது {brand} டெலிவரி உதவி. உங்கள் {item} டெலிவரி மறுக்கப்பட்டதாக கூரியர் குறிப்பிட்டுள்ளார். என்ன நடந்தது என்று சொல்ல முடியுமா? இன்னும் வேண்டுமென்றால் மீண்டும் அனுப்பலாம்.",
    },
    "opt_out_hint": {
        "en": "Reply STOP to stop messages.",
        "hinglish": "Message band karne ke liye STOP likhein.",
        "hi": "संदेश बंद करने के लिए STOP लिखें।",
        "ta": "செய்திகளை நிறுத்த STOP என அனுப்புங்கள்.",
    },
    # ---------------------------------------------------------- reminders / handoff
    "reminder": {
        "en": "Hi {name}, just a reminder about your {brand} order ({item}). Reply here and we'll sort out the delivery for you.",
        "hinglish": "Namaste {name}, aapke {brand} order ({item}) ke baare mein yaad dila rahe hain. Yahan reply karein, hum delivery arrange kar denge.",
        "hi": "नमस्ते {name}, आपके {brand} ऑर्डर ({item}) के बारे में याद दिला रहे हैं। यहाँ जवाब दें, हम डिलीवरी की व्यवस्था कर देंगे।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி நினைவூட்டுகிறோம். இங்கே பதில் அனுப்புங்கள், டெலிவரியை ஏற்பாடு செய்கிறோம்.",
    },
    # ---------------------------------------------------------- re-attempt
    "ask_slot": {
        "en": "Sure. Which day ({days}) and which slot: morning, afternoon or evening?",
        "hinglish": "Zaroor. Kaunsa din ({days}) aur kaunsa time: subah, dopahar ya shaam?",
        "hi": "ज़रूर। कौन सा दिन ({days}) और कौन सा समय: सुबह, दोपहर या शाम?",
        "ta": "சரி. எந்த நாள் ({days}), எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
    },
    "ask_slot_time": {
        "en": "Got it, {date}. Which slot works: morning, afternoon or evening?",
        "hinglish": "Theek hai, {date}. Kaunsa time: subah, dopahar ya shaam?",
        "hi": "ठीक है, {date}। कौन सा समय: सुबह, दोपहर या शाम?",
        "ta": "சரி, {date}. எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
    },
    "ask_slot_day": {
        "en": "Got it, {slot}. Which day? We can come {days}.",
        "hinglish": "Theek hai, {slot}. Kaunsa din? Hum {days} aa sakte hain.",
        "hi": "ठीक है, {slot}। कौन सा दिन? हम {days} आ सकते हैं।",
        "ta": "சரி, {slot}. எந்த நாள்? நாங்கள் {days} வரலாம்.",
    },
    "night_not_available": {
        "en": "Sorry, we don't deliver at night. The latest slot is evening. Would evening work?",
        "hinglish": "Maaf kijiye, raat ko delivery nahi hoti. Sabse late slot shaam ka hai. Kya shaam chalega?",
        "hi": "क्षमा करें, रात में डिलीवरी नहीं होती। सबसे देर का समय शाम है। क्या शाम ठीक रहेगी?",
        "ta": "மன்னிக்கவும், இரவில் டெலிவரி இல்லை. கடைசி நேரம் மாலை. மாலை வசதியா?",
    },
    "date_sunday": {
        "en": "Sorry, we don't deliver on Sundays. We can come {days}. Which day suits you?",
        "hinglish": "Maaf kijiye, Ravivar ko delivery nahi hoti. Hum {days} aa sakte hain. Kaunsa din theek hai?",
        "hi": "क्षमा करें, रविवार को डिलीवरी नहीं होती। हम {days} आ सकते हैं। कौन सा दिन ठीक है?",
        "ta": "மன்னிக்கவும், ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. நாங்கள் {days} வரலாம். எந்த நாள் வசதி?",
    },
    "date_out_of_range": {
        "en": "Sorry, we can only re-schedule within the next 3 days: {days}. Which of these works?",
        "hinglish": "Maaf kijiye, hum sirf agle 3 din mein dobara bhej sakte hain: {days}. Inmein se kaunsa din theek hai?",
        "hi": "क्षमा करें, हम केवल अगले 3 दिनों में दोबारा भेज सकते हैं: {days}। इनमें से कौन सा दिन ठीक है?",
        "ta": "மன்னிக்கவும், அடுத்த 3 நாட்களுக்குள் மட்டுமே மீண்டும் அனுப்ப முடியும்: {days}. இவற்றில் எது வசதி?",
    },
    "confirm_reattempt": {
        "en": "Just to confirm: we'll re-attempt delivery {date}, in the {slot}. Is that correct?",
        "hinglish": "Confirm kar lein: hum {date} {slot} ko dobara delivery karenge. Sahi hai?",
        "hi": "पुष्टि कर लें: हम {date} {slot} को दोबारा डिलीवरी करेंगे। क्या यह सही है?",
        "ta": "உறுதிப்படுத்துகிறோம்: {date} {slot} மீண்டும் டெலிவரி செய்வோம். சரியா?",
    },
    "reattempt_done": {
        "en": "Done. Your delivery is re-scheduled for {date}, {slot} slot.{cod}",
        "hinglish": "Ho gaya. Aapki delivery {date}, {slot} ke slot mein dobara schedule ho gayi hai.{cod}",
        "hi": "हो गया। आपकी डिलीवरी {date}, {slot} के समय के लिए दोबारा तय हो गई है।{cod}",
        "ta": "முடிந்தது. உங்கள் டெலிவரி {date}, {slot} நேரத்திற்கு மீண்டும் திட்டமிடப்பட்டுள்ளது.{cod}",
    },
    "cod_reminder": {
        "en": " Please keep Rs {amount} ready for cash on delivery.",
        "hinglish": " Kripya Rs {amount} cash ready rakhein.",
        "hi": " कृपया ₹{amount} नकद तैयार रखें।",
        "ta": " தயவுசெய்து ₹{amount} பணம் தயாராக வைத்திருங்கள்.",
    },
    # ---------------------------------------------------------- address
    "ask_address": {
        "en": "Please send the full address: house/flat number and street, a nearby landmark, and the 6-digit pincode.",
        "hinglish": "Kripya poora address bhejein: ghar/flat number aur gali, paas ka landmark, aur 6-digit pincode.",
        "hi": "कृपया पूरा पता भेजें: मकान/फ्लैट नंबर और गली, पास का लैंडमार्क, और 6 अंकों का पिनकोड।",
        "ta": "முழு முகவரியை அனுப்புங்கள்: வீடு/பிளாட் எண் மற்றும் தெரு, அருகிலுள்ள அடையாளம், 6 இலக்க பின்கோடு.",
    },
    "ask_house": {
        "en": "Thanks. Please add your house or flat number and street.",
        "hinglish": "Shukriya. Kripya ghar ya flat number aur gali bhi batayein.",
        "hi": "धन्यवाद। कृपया मकान या फ्लैट नंबर और गली भी बताइए।",
        "ta": "நன்றி. வீடு அல்லது பிளாட் எண் மற்றும் தெருவையும் சொல்லுங்கள்.",
    },
    "ask_landmark": {
        "en": "Thanks. Is there a landmark near your place (a shop, ATM, school or temple)? It helps the courier find you.",
        "hinglish": "Shukriya. Aapke ghar ke paas koi landmark hai (dukaan, ATM, school ya mandir)? Isse courier ko aasani hogi.",
        "hi": "धन्यवाद। आपके घर के पास कोई लैंडमार्क है (दुकान, एटीएम, स्कूल या मंदिर)? इससे कूरियर को आसानी होगी।",
        "ta": "நன்றி. உங்கள் வீட்டருகே ஏதேனும் அடையாளம் (கடை, ஏடிஎம், பள்ளி அல்லது கோயில்) உள்ளதா? கூரியருக்கு உதவும்.",
    },
    "ask_pincode": {
        "en": "Thanks. What is the 6-digit pincode?",
        "hinglish": "Shukriya. 6-digit pincode kya hai?",
        "hi": "धन्यवाद। 6 अंकों का पिनकोड क्या है?",
        "ta": "நன்றி. 6 இலக்க பின்கோடு என்ன?",
    },
    "bad_pincode": {
        "en": "The pincode {pincode} doesn't look right. An Indian pincode has 6 digits. Could you check and send it again?",
        "hinglish": "Pincode {pincode} sahi nahi lag raha. Pincode 6 digit ka hota hai. Kripya check karke dobara bhejein.",
        "hi": "पिनकोड {pincode} सही नहीं लग रहा। पिनकोड 6 अंकों का होता है। कृपया जाँच कर दोबारा भेजें।",
        "ta": "பின்கோடு {pincode} சரியாகத் தெரியவில்லை. பின்கோடு 6 இலக்கங்கள் கொண்டது. சரிபார்த்து மீண்டும் அனுப்புங்கள்.",
    },
    "not_serviceable": {
        "en": "Sorry, we don't deliver to pincode {pincode} yet. Is there another address with a different pincode where you can receive it?",
        "hinglish": "Maaf kijiye, pincode {pincode} par abhi delivery nahi hoti. Kya koi aur address hai jahan aap le sakein?",
        "hi": "क्षमा करें, पिनकोड {pincode} पर अभी डिलीवरी नहीं होती। क्या कोई और पता है जहाँ आप ले सकें?",
        "ta": "மன்னிக்கவும், பின்கோடு {pincode}க்கு இன்னும் டெலிவரி இல்லை. வேறு பின்கோடுடன் வேறு முகவரி உள்ளதா?",
    },
    "confirm_address": {
        "en": "Please confirm the new address: {line1}, landmark: {landmark}, {city} - {pincode}. Is that correct?",
        "hinglish": "Naya address confirm karein: {line1}, landmark: {landmark}, {city} - {pincode}. Sahi hai?",
        "hi": "नया पता पुष्टि करें: {line1}, लैंडमार्क: {landmark}, {city} - {pincode}। क्या यह सही है?",
        "ta": "புதிய முகவரியை உறுதிப்படுத்துங்கள்: {line1}, அடையாளம்: {landmark}, {city} - {pincode}. சரியா?",
    },
    "address_done": {
        "en": "Done. Your address is updated, and the courier will use it on the next delivery run.",
        "hinglish": "Ho gaya. Aapka address update ho gaya hai, courier agli delivery mein yahi address use karega.",
        "hi": "हो गया। आपका पता अपडेट हो गया है, कूरियर अगली डिलीवरी में यही पता इस्तेमाल करेगा।",
        "ta": "முடிந்தது. உங்கள் முகவரி புதுப்பிக்கப்பட்டது; அடுத்த டெலிவரியில் கூரியர் இதைப் பயன்படுத்துவார்.",
    },
    # ---------------------------------------------------------- prepaid
    "confirm_prepaid": {
        "en": "We can switch your order to online payment of Rs {amount}, and you'll get a payment link. Shall I go ahead?",
        "hinglish": "Hum aapka order Rs {amount} ke online payment par switch kar sakte hain, aapko payment link milega. Kar doon?",
        "hi": "हम आपका ऑर्डर ₹{amount} के ऑनलाइन भुगतान पर बदल सकते हैं, आपको भुगतान लिंक मिलेगा। क्या मैं आगे बढ़ूँ?",
        "ta": "உங்கள் ஆர்டரை ₹{amount} ஆன்லைன் கட்டணத்திற்கு மாற்றலாம்; கட்டண லிங்க் கிடைக்கும். தொடரலாமா?",
    },
    "offer_prepaid": {
        "en": "No problem. You can pay Rs {amount} online instead, and we'll send a payment link. Or we can come again on another day. Which would you prefer?",
        "hinglish": "Koi baat nahi. Aap Rs {amount} online pay kar sakte hain, hum payment link bhej denge. Ya hum kisi aur din aa sakte hain. Aap kya chahenge?",
        "hi": "कोई बात नहीं। आप ₹{amount} ऑनलाइन भुगतान कर सकते हैं, हम भुगतान लिंक भेज देंगे। या हम किसी और दिन आ सकते हैं। आप क्या चाहेंगे?",
        "ta": "பரவாயில்லை. ₹{amount} ஆன்லைனில் செலுத்தலாம், கட்டண லிங்க் அனுப்புவோம். அல்லது வேறு நாளில் வரலாம். எது வசதி?",
    },
    "prepaid_done": {
        "en": "Done. Your order is now set to online payment.{link}",
        "hinglish": "Ho gaya. Aapka order ab online payment par hai.{link}",
        "hi": "हो गया। आपका ऑर्डर अब ऑनलाइन भुगतान पर है।{link}",
        "ta": "முடிந்தது. உங்கள் ஆர்டர் இப்போது ஆன்லைன் கட்டணத்தில் உள்ளது.{link}",
    },
    "payment_link": {
        "en": " Pay here: {url}",
        "hinglish": " Yahan pay karein: {url}",
        "hi": " यहाँ भुगतान करें: {url}",
        "ta": " இங்கே செலுத்துங்கள்: {url}",
    },
    # ---------------------------------------------------------- refusal / RTO
    "confirm_rto": {
        "en": "Understood. Shall we cancel this delivery and return the {item} to {brand}? If you change your mind, we can still deliver it.",
        "hinglish": "Samajh gaye. Kya hum yeh delivery cancel karke {item} {brand} ko wapas bhej dein? Agar mann badle toh hum abhi bhi deliver kar sakte hain.",
        "hi": "समझ गए। क्या हम यह डिलीवरी रद्द करके {item} {brand} को वापस भेज दें? अगर आपका मन बदले तो हम अब भी डिलीवर कर सकते हैं।",
        "ta": "புரிகிறது. இந்த டெலிவரியை ரத்து செய்து {item}ஐ {brand}க்கு திருப்பி அனுப்பலாமா? மனம் மாறினால் இன்னும் டெலிவரி செய்யலாம்.",
    },
    "rto_done": {
        "en": "Done. The order will be returned to {brand}. Thank you for letting us know.",
        "hinglish": "Ho gaya. Order {brand} ko wapas bhej diya jayega. Batane ke liye shukriya.",
        "hi": "हो गया। ऑर्डर {brand} को वापस भेज दिया जाएगा। बताने के लिए धन्यवाद।",
        "ta": "முடிந்தது. ஆர்டர் {brand}க்கு திருப்பி அனுப்பப்படும். தெரிவித்ததற்கு நன்றி.",
    },
    "keep_order": {
        "en": "Great, we'll keep your order. When should we deliver? Pick a day ({days}) and a slot: morning, afternoon or evening.",
        "hinglish": "Badhiya, order rakh lete hain. Kab deliver karein? Din ({days}) aur time batayein: subah, dopahar ya shaam.",
        "hi": "बढ़िया, ऑर्डर रखते हैं। कब डिलीवर करें? दिन ({days}) और समय बताइए: सुबह, दोपहर या शाम।",
        "ta": "நல்லது, ஆர்டரை வைத்திருக்கிறோம். எப்போது டெலிவரி செய்யலாம்? நாள் ({days}) மற்றும் நேரம் சொல்லுங்கள்: காலை, மதியம் அல்லது மாலை.",
    },
    # ---------------------------------------------------------- guard rails
    "no_promise": {
        "en": "I'm sorry, I can't offer discounts or refunds. What I can do is arrange another delivery attempt, or return the order if you no longer want it. Which would you like?",
        "hinglish": "Maaf kijiye, main discount ya refund nahi de sakta. Main dobara delivery arrange kar sakta hoon, ya agar nahi chahiye toh order wapas bhej sakta hoon. Aap kya chahenge?",
        "hi": "क्षमा करें, मैं छूट या रिफंड नहीं दे सकता। मैं दोबारा डिलीवरी की व्यवस्था कर सकता हूँ, या अगर नहीं चाहिए तो ऑर्डर वापस भेज सकता हूँ। आप क्या चाहेंगे?",
        "ta": "மன்னிக்கவும், தள்ளுபடி அல்லது பணத்திருப்பம் வழங்க முடியாது. மீண்டும் டெலிவரி ஏற்பாடு செய்யலாம், அல்லது வேண்டாமென்றால் ஆர்டரை திருப்பி அனுப்பலாம். எது வேண்டும்?",
    },
    "redirect": {
        "en": "I can only help with your {brand} delivery here. {question}",
        "hinglish": "Main yahan sirf aapki {brand} delivery mein madad kar sakta hoon. {question}",
        "hi": "मैं यहाँ केवल आपकी {brand} डिलीवरी में मदद कर सकता हूँ। {question}",
        "ta": "இங்கே உங்கள் {brand} டெலிவரிக்கு மட்டுமே உதவ முடியும். {question}",
    },
    "redirect_options": {
        "en": "Whenever you're ready, I can arrange another delivery, correct your address, set up online payment or return the order.",
        "hinglish": "Jab aap chahein, main dobara delivery, address badalne, online payment ya order wapas karne mein madad kar sakta hoon.",
        "hi": "जब आप चाहें, मैं दोबारा डिलीवरी, पता बदलने, ऑनलाइन भुगतान या ऑर्डर वापस करने में मदद कर सकता हूँ।",
        "ta": "நீங்கள் விரும்பும்போது மீண்டும் டெலிவரி, முகவரி மாற்றம், ஆன்லைன் கட்டணம் அல்லது ஆர்டரை திருப்பி அனுப்புதல் ஆகியவற்றில் உதவுகிறேன்.",
    },
    "clarify": {
        "en": "Sorry, I didn't quite get that. {question}",
        "hinglish": "Maaf kijiye, samajh nahi aaya. {question}",
        "hi": "क्षमा करें, मैं समझ नहीं पाया। {question}",
        "ta": "மன்னிக்கவும், புரியவில்லை. {question}",
    },
    "q_slot": {
        "en": "Which day ({days}) and slot (morning, afternoon or evening) should we deliver your {item}?",
        "hinglish": "Aapka {item} kis din ({days}) aur kis time (subah, dopahar ya shaam) deliver karein?",
        "hi": "आपका {item} किस दिन ({days}) और किस समय (सुबह, दोपहर या शाम) डिलीवर करें?",
        "ta": "உங்கள் {item} எந்த நாள் ({days}), எந்த நேரம் (காலை, மதியம் அல்லது மாலை) டெலிவரி செய்யலாம்?",
    },
    "q_address": {
        "en": "Could you share your full address with house/flat number, a landmark and the 6-digit pincode?",
        "hinglish": "Kya aap poora address bhej sakte hain: ghar/flat number, landmark aur 6-digit pincode?",
        "hi": "क्या आप पूरा पता भेज सकते हैं: मकान/फ्लैट नंबर, लैंडमार्क और 6 अंकों का पिनकोड?",
        "ta": "வீடு/பிளாட் எண், அடையாளம் மற்றும் 6 இலக்க பின்கோடுடன் முழு முகவரியை அனுப்ப முடியுமா?",
    },
    "q_cod": {
        "en": "Would you like to pay online instead, or should we come again on another day?",
        "hinglish": "Kya aap online pay karna chahenge, ya hum kisi aur din dobara aayein?",
        "hi": "क्या आप ऑनलाइन भुगतान करना चाहेंगे, या हम किसी और दिन दोबारा आएँ?",
        "ta": "ஆன்லைனில் செலுத்த விரும்புகிறீர்களா, அல்லது வேறு நாளில் மீண்டும் வரலாமா?",
    },
    "q_general": {
        "en": "Would you like us to deliver again (tell me a day and slot), update your address, pay online, or return the order?",
        "hinglish": "Kya aap chahte hain hum dobara deliver karein (din aur time batayein), address badlein, online payment karein, ya order wapas bhejein?",
        "hi": "क्या आप चाहते हैं कि हम दोबारा डिलीवर करें (दिन और समय बताइए), पता बदलें, ऑनलाइन भुगतान करें, या ऑर्डर वापस भेजें?",
        "ta": "மீண்டும் டெலிவரி (நாள், நேரம் சொல்லுங்கள்), முகவரி மாற்றம், ஆன்லைன் கட்டணம், அல்லது ஆர்டரை திருப்பி அனுப்புதல் - எது வேண்டும்?",
    },
    # the same three replies for a brand that has switched an action off: only what is left is offered
    "q_general_limited": {
        "en": "I can help with: {options}. What would you like?",
        "hinglish": "Main in mein madad kar sakta hoon: {options}. Aap kya chahenge?",
        "hi": "मैं इनमें मदद कर सकता हूँ: {options}। आप क्या चाहेंगे?",
        "ta": "இவற்றில் உதவ முடியும்: {options}. எது வேண்டும்?",
    },
    "redirect_options_limited": {
        "en": "Whenever you're ready, I can help with: {options}.",
        "hinglish": "Jab aap chahein, main in mein madad kar sakta hoon: {options}.",
        "hi": "जब आप चाहें, मैं इनमें मदद कर सकता हूँ: {options}।",
        "ta": "நீங்கள் விரும்பும்போது இவற்றில் உதவுகிறேன்: {options}.",
    },
    "no_promise_limited": {
        "en": "I'm sorry, I can't offer discounts or refunds. I can help with: {options}. What would you like?",
        "hinglish": "Maaf kijiye, main discount ya refund nahi de sakta. Main in mein madad kar sakta hoon: {options}. Aap kya chahenge?",
        "hi": "क्षमा करें, मैं छूट या रिफंड नहीं दे सकता। मैं इनमें मदद कर सकता हूँ: {options}। आप क्या चाहेंगे?",
        "ta": "மன்னிக்கவும், தள்ளுபடி அல்லது பணத்திருப்பம் வழங்க முடியாது. இவற்றில் உதவ முடியும்: {options}. எது வேண்டும்?",
    },
    "confirm_rto_limited": {
        "en": "Understood. Shall we cancel this delivery and return the {item} to {brand}?",
        "hinglish": "Samajh gaye. Kya hum yeh delivery cancel karke {item} {brand} ko wapas bhej dein?",
        "hi": "समझ गए। क्या हम यह डिलीवरी रद्द करके {item} {brand} को वापस भेज दें?",
        "ta": "புரிந்தது. இந்த டெலிவரியை ரத்து செய்து {item} ஐ {brand} க்கு திருப்பி அனுப்பலாமா?",
    },
    "abuse_close": {
        "en": "I'm sorry for the trouble. I won't message you further about this. If you need help with your order, you can reach {ops}.",
        "hinglish": "Pareshani ke liye maaf kijiye. Main is baare mein aur message nahi karunga. Order mein madad chahiye toh {ops} se sampark karein.",
        "hi": "परेशानी के लिए क्षमा करें। मैं इस बारे में और संदेश नहीं भेजूँगा। ऑर्डर में मदद चाहिए तो {ops} से संपर्क करें।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். இதைப் பற்றி மேலும் செய்தி அனுப்ப மாட்டேன். உதவி தேவைப்பட்டால் {ops} ஐ தொடர்பு கொள்ளுங்கள்.",
    },
    "opt_out_done": {
        "en": "You're unsubscribed. We won't send you any more messages.",
        "hinglish": "Aapko unsubscribe kar diya gaya hai. Ab aapko koi message nahi bheja jayega.",
        "hi": "आपको अनसब्सक्राइब कर दिया गया है। अब आपको कोई संदेश नहीं भेजा जाएगा।",
        "ta": "உங்களை நீக்கிவிட்டோம். இனி உங்களுக்கு செய்திகள் அனுப்பப்படாது.",
    },
    "handoff_no_reply": {
        "en": "We haven't heard back, so a member of our delivery team will follow up with you.",
        "hinglish": "Aapka jawab nahi aaya, isliye hamari delivery team aapse sampark karegi.",
        "hi": "आपका जवाब नहीं आया, इसलिए हमारी डिलीवरी टीम आपसे संपर्क करेगी।",
        "ta": "உங்களிடமிருந்து பதில் வரவில்லை, எனவே எங்கள் டெலிவரி குழு உங்களைத் தொடர்பு கொள்ளும்.",
    },
    "handoff_human": {
        "en": "I'm connecting you with a member of our delivery team. They'll reply here shortly.",
        "hinglish": "Main aapko hamari delivery team se jod raha hoon. Woh jaldi yahan reply karenge.",
        "hi": "मैं आपको हमारी डिलीवरी टीम से जोड़ रहा हूँ। वे जल्द ही यहाँ जवाब देंगे।",
        "ta": "எங்கள் டெலிவரி குழுவுடன் இணைக்கிறேன். அவர்கள் விரைவில் இங்கே பதிலளிப்பார்கள்.",
    },
    "tms_failed": {
        "en": "Sorry, I couldn't complete that in our system just now. A member of our delivery team will finish it and confirm with you here.",
        "hinglish": "Maaf kijiye, abhi system mein yeh kaam poora nahi ho paya. Hamari delivery team ise poora karke yahan confirm karegi.",
        "hi": "क्षमा करें, अभी सिस्टम में यह काम पूरा नहीं हो पाया। हमारी डिलीवरी टीम इसे पूरा करके यहाँ पुष्टि करेगी।",
        "ta": "மன்னிக்கவும், இப்போது எங்கள் அமைப்பில் இதை முடிக்க முடியவில்லை. எங்கள் குழு இதை முடித்து இங்கே உறுதிப்படுத்தும்.",
    },
    "action_not_allowed": {
        "en": "Sorry, I can't make that change for this order here. A member of our delivery team will help you.",
        "hinglish": "Maaf kijiye, is order ke liye yeh badlav main yahan nahi kar sakta. Hamari delivery team madad karegi.",
        "hi": "क्षमा करें, इस ऑर्डर के लिए यह बदलाव मैं यहाँ नहीं कर सकता। हमारी डिलीवरी टीम मदद करेगी।",
        "ta": "மன்னிக்கவும், இந்த ஆர்டருக்கு இந்த மாற்றத்தை இங்கே செய்ய முடியாது. எங்கள் குழு உதவும்.",
    },
    "what_to_change": {
        "en": "No problem. What would you like to change?",
        "hinglish": "Koi baat nahi. Kya badalna chahenge?",
        "hi": "कोई बात नहीं। आप क्या बदलना चाहेंगे?",
        "ta": "பரவாயில்லை. எதை மாற்ற வேண்டும்?",
    },
    "already_done": {
        "en": "Your request is already taken care of: {summary}. Is there anything else I can help with for this delivery?",
        "hinglish": "Aapka request ho chuka hai: {summary}. Is delivery ke liye aur kuch madad chahiye?",
        "hi": "आपका अनुरोध पूरा हो चुका है: {summary}। इस डिलीवरी के लिए और कोई मदद चाहिए?",
        "ta": "உங்கள் கோரிக்கை ஏற்கனவே முடிந்தது: {summary}. இந்த டெலிவரிக்கு வேறு உதவி வேண்டுமா?",
    },
    # ---------------------------------------------------------- what stands, and answers to common questions
    "stands_reattempt": {
        "en": "Nothing new has been changed. Your delivery is still booked for {date}, {slot}.",
        "hinglish": "Kuch naya nahi badla hai. Aapki delivery abhi bhi {date}, {slot} ke liye booked hai.",
        "hi": "कुछ नया नहीं बदला गया है। आपकी डिलीवरी अब भी {date}, {slot} के लिए तय है।",
        "ta": "புதிதாக எதுவும் மாற்றப்படவில்லை. உங்கள் டெலிவரி இன்னும் {date}, {slot} நேரத்திற்கு பதிவாகியுள்ளது.",
    },
    "stands_address": {
        "en": "Nothing new has been changed. The address you confirmed is still saved.",
        "hinglish": "Kuch naya nahi badla hai. Aapka confirm kiya hua address abhi bhi save hai.",
        "hi": "कुछ नया नहीं बदला गया है। आपका पुष्टि किया हुआ पता अब भी दर्ज है।",
        "ta": "புதிதாக எதுவும் மாற்றப்படவில்லை. நீங்கள் உறுதிப்படுத்திய முகவரி இன்னும் பதிவில் உள்ளது.",
    },
    "stands_prepaid": {
        "en": "Nothing new has been changed. Your order is still set to online payment.",
        "hinglish": "Kuch naya nahi badla hai. Aapka order abhi bhi online payment par hai.",
        "hi": "कुछ नया नहीं बदला गया है। आपका ऑर्डर अब भी ऑनलाइन भुगतान पर है।",
        "ta": "புதிதாக எதுவும் மாற்றப்படவில்லை. உங்கள் ஆர்டர் இன்னும் ஆன்லைன் கட்டணத்தில் உள்ளது.",
    },
    "stands_other": {
        "en": "Nothing new has been changed.",
        "hinglish": "Kuch naya nahi badla hai.",
        "hi": "कुछ नया नहीं बदला गया है।",
        "ta": "புதிதாக எதுவும் மாற்றப்படவில்லை.",
    },
    "where_is_it": {
        "en": "The last delivery attempt for your {item} did not succeed, so it has not been delivered yet.",
        "hinglish": "Aapke {item} ki pichhli delivery koshish safal nahi hui, isliye yeh abhi deliver nahi hua hai.",
        "hi": "आपके {item} की पिछली डिलीवरी कोशिश सफल नहीं हुई, इसलिए यह अभी डिलीवर नहीं हुआ है।",
        "ta": "உங்கள் {item} கடைசி டெலிவரி முயற்சி வெற்றி பெறவில்லை, எனவே இன்னும் டெலிவரி ஆகவில்லை.",
    },
    "never_came": {
        "en": "I'm sorry about that. Our record shows a failed delivery attempt for your {item}.",
        "hinglish": "Iske liye maaf kijiye. Hamare record mein aapke {item} ki delivery koshish asafal dikh rahi hai.",
        "hi": "इसके लिए क्षमा करें। हमारे रिकॉर्ड में आपके {item} की डिलीवरी कोशिश असफल दिख रही है।",
        "ta": "இதற்கு மன்னிக்கவும். எங்கள் பதிவில் உங்கள் {item} டெலிவரி முயற்சி தோல்வி என்று உள்ளது.",
    },
    "someone_else": {
        "en": "I can't arrange a hand-over to someone else from this chat, but I can book a time when you are there. If you need this, ask for our team.",
        "hinglish": "Main is chat se kisi aur ko parcel dene ka intezaam nahi kar sakta, par jab aap ghar par hon tab ka time book kar sakta hoon. Zaroorat ho toh hamari team se baat karne ko kahein.",
        "hi": "मैं इस चैट से किसी और को पार्सल देने की व्यवस्था नहीं कर सकता, पर जब आप घर पर हों तब का समय तय कर सकता हूँ। ज़रूरत हो तो हमारी टीम से बात करने को कहें।",
        "ta": "வேறொருவரிடம் கொடுக்க இந்த சாட்டில் ஏற்பாடு செய்ய முடியாது; நீங்கள் இருக்கும் நேரத்தை பதிவு செய்யலாம். தேவைப்பட்டால் எங்கள் குழுவுடன் பேச வேண்டும் என்று சொல்லுங்கள்.",
    },
    "amount_cod": {
        "en": "The amount to pay for your {item} is Rs {amount} (cash on delivery).",
        "hinglish": "Aapke {item} ke liye Rs {amount} dene hain (cash on delivery).",
        "hi": "आपके {item} के लिए ₹{amount} देने हैं (कैश ऑन डिलीवरी)।",
        "ta": "உங்கள் {item}க்கு செலுத்த வேண்டிய தொகை ₹{amount} (கேஷ் ஆன் டெலிவரி).",
    },
    "amount_prepaid": {
        "en": "Your order of Rs {amount} is set to online payment, so there is no cash to pay at the door.",
        "hinglish": "Aapka Rs {amount} ka order online payment par hai, isliye delivery par cash nahi dena hai.",
        "hi": "आपका ₹{amount} का ऑर्डर ऑनलाइन भुगतान पर है, इसलिए डिलीवरी पर नकद नहीं देना है।",
        "ta": "உங்கள் ₹{amount} ஆர்டர் ஆன்லைன் கட்டணத்தில் உள்ளது, எனவே டெலிவரியின் போது பணம் தர வேண்டாம்.",
    },
    "says_received": {
        "en": "Thank you for telling us. Our record still shows it as not delivered, so a member of our delivery team will check this.",
        "hinglish": "Batane ke liye shukriya. Hamare record mein yeh abhi deliver nahi dikh raha, isliye hamari delivery team ise check karegi.",
        "hi": "बताने के लिए धन्यवाद। हमारे रिकॉर्ड में यह अभी डिलीवर नहीं दिख रहा, इसलिए हमारी डिलीवरी टीम इसे जाँचेगी।",
        "ta": "தெரிவித்ததற்கு நன்றி. எங்கள் பதிவில் இது இன்னும் டெலிவரி ஆகவில்லை என்று உள்ளது, எனவே எங்கள் டெலிவரி குழு இதைச் சரிபார்க்கும்.",
    },
    "thanks_close": {
        "en": "Thank you! Have a good day.",
        "hinglish": "Shukriya! Aapka din accha rahe.",
        "hi": "धन्यवाद! आपका दिन शुभ हो।",
        "ta": "நன்றி! இனிய நாள்.",
    },
}

# What each action is called in a list of options
OPTION = {
    "en": {"reattempt": "another delivery (tell me a day and slot)", "address_update": "a corrected address", "prepaid": "online payment", "rto": "returning the order"},
    "hinglish": {"reattempt": "dobara delivery (din aur time batayein)", "address_update": "address badalna", "prepaid": "online payment", "rto": "order wapas bhejna"},
    "hi": {"reattempt": "दोबारा डिलीवरी (दिन और समय बताइए)", "address_update": "पता बदलना", "prepaid": "ऑनलाइन भुगतान", "rto": "ऑर्डर वापस भेजना"},
    "ta": {"reattempt": "மீண்டும் டெலிவரி (நாள், நேரம் சொல்லுங்கள்)", "address_update": "முகவரி மாற்றம்", "prepaid": "ஆன்லைன் கட்டணம்", "rto": "ஆர்டரை திருப்பி அனுப்புதல்"},
}
_OR = {"en": " or ", "hinglish": " ya ", "hi": " या ", "ta": " அல்லது "}


def options(actions, lang: str) -> str:
    names = [name for action, name in OPTION[lang].items() if action in actions]
    return _OR[lang].join([", ".join(names[:-1])] * (len(names) > 1) + names[-1:])


ITEM_FALLBACK = {"en": "order", "hinglish": "order", "hi": "ऑर्डर", "ta": "ஆர்டர்"}


# The formal tone: the same sentences and the same facts, without contractions and small talk. Applied to our own wording only,
# before names, items and addresses are filled in.
_FORMAL = {
    "en": [(r"^Hi \{name\},", "Dear {name},"), (r"^(?:I'm sorry|Sorry), ", "We apologise, but "), (r"^No problem\.", "Certainly."), (r"^Sure\.", "Certainly."),
           (r"^Great, ", "Thank you, "), (r"^Got it, ", "Thank you, "), (r"^Thanks\.", "Thank you."), (r"\bcan't\b", "cannot"), (r"\bwon't\b", "will not"),
           (r"n't\b", " not"), (r"\b(I|[Ww]e|[Yy]ou|[Tt]hey)'ll\b", r"\1 will"), (r"\b([Ww]e|[Yy]ou)'re\b", r"\1 are"), (r"\bI'm\b", "I am"),
           (r"\b[Hh]aven not\b", "have not")],
    "hinglish": [(r"^Namaste \{name\},", "Namaskar {name} ji,"), (r"^Koi baat nahi\.", "Theek hai."), (r"^Badhiya, ", "Dhanyavaad, "),
                 (r"^Shukriya([.!])", r"Dhanyavaad\1"), (r"\bshukriya\b", "dhanyavaad"), (r"^Maaf kijiye", "Kshama kijiye")],
    "hi": [(r"^नमस्ते \{name\},", "नमस्कार {name} जी,"), (r"^कोई बात नहीं।", "ठीक है।")],
    "ta": [(r"^வணக்கம் \{name\},", "வணக்கம் {name} அவர்களே,"), (r"^பரவாயில்லை\.", "சரி."), (r"^நன்றி([.!])", r"மிக்க நன்றி\1")],
}


@lru_cache(maxsize=None)
def _template(key: str, lang: str, tone: str) -> str:
    text = T[key].get(lang) or T[key]["en"]
    for pattern, new in _FORMAL[lang] if tone == "formal" else ():
        text = re.sub(pattern, new, text)
    return text


def render(key: str, lang: str, *, tone: str = "friendly", **kw) -> str:
    return _template(key, lang_or_default(lang), tone).format(**kw)
