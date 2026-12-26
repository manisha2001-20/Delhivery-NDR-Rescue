"""Ideas behind customer messages, in four languages: the reasons people give instead of naming what they want.

intent_patterns.py covers direct wordings ("I did not order this"). Many customers only state a reason ("bought it at
a shop already", "the ATM is dry", "I can't type, somebody ring me"). Each pattern here is one such idea. They were
developed on data/heldout/development_v6.jsonl, written by an author who had not seen the rules.

Input: normalised text, as in intent_patterns.py.
"""
from __future__ import annotations

import re

from app.agents.intent_patterns import NAHI, NAHI_HI, _any, gap

_THING_EN = r"(?:it|this|that|them|(?:the|this|that|my|your|any)\s+(?:\w+\s+)?(?:parcel|package|order|delivery|item|product|box|one))"
_THING_HING = r"(?:parcel|order|saman|samaan|delivery|item|box|packet|ise|isko|ye|yeh)"
_THING_HI = r"(?:पार्सल|ऑर्डर|सामान|डिलीवरी|डिब्बा|पैकेट|इसे|इसको|यह|ये)"
_THING_TA = r"(?:பார்சல|ஆர்டர|பொருள|இத|இது)"

# ------------------------------------------------------------------ the parcel is not wanted
NOT_TAKING = _any(
    r"\b(?:won't|will\s+not|not\s+going\s+to|refuse\s+to|don't\s+(?:want|wish)\s+to|not)\s+(?:be\s+)?(?:tak(?:e|ing)|accept(?:ing)?|receiv(?:e|ing)|collect(?:ing)?)\s+"
    + _THING_EN + r"\b(?!\s+(?:today|now|until|till|before|to\s+the))",
    r"\brefus(?:e|ing)\s+" + _THING_EN + r"\b",
    r"\b" + _THING_HING + r"\s+" + gap(2) + r"(?:accept|receive)\s+nahi\s+kar", r"\b" + _THING_HING + r"\s+(?:hi\s+|to\s+)?nahi\s+(?:lena|lunga|lungi|lenge|leni)\b",
    r"\bnahi\s+(?:lena|lunga|lungi|lenge)\s+(?:hai\s+)?" + _THING_HING + r"\b", r"\blena\s+(?:hi\s+)?nahi\s+(?:hai|h)\b",
    _THING_HI + r"\s+" + gap(3) + NAHI_HI + r"\s+(?:लेना|लूँगा|लूंगा|लूँगी|लूंगी|लेंगे|लेनी)", r"(?:हम|मैं)\s+" + gap(1) + NAHI_HI + r"\s+(?:लेंगे|लूँगा|लूंगा|लूँगी|लूंगी)",
    r"வாங்க\s*மாட்ட|வாங்கிக்க\s*மாட்ட|எடுத்துக்க\s*மாட்ட|வாங்க\s*மாட்டோம்|வாங்க\s*மாட்டேன்",
    r"\b(?:won't|will\s+not|not\s+going\s+to)\s+(?:open|touch|pay\s+for)\s+(?:the\s+door\s+for\s+)?(?:it|this|that)\b", r"(?:हाथ\s+(?:भी\s+)?नहीं\s+लगा|नहीं\s+रखना|नहीं\s+रखूँगा|नहीं\s+रखूंगा|नहीं\s+रखेंगे)", r"\bnahi\s+(?:rakhna|rakhunga|rakhungi|rakhenge)\b|\bhaath\s+(?:bhi\s+)?nahi\s+laga", r"\bmood\s+(?:change|badal)|\bchanged\s+my\s+mind\b|\bmind\s+change\b|\biraada\s+badal", r"मन\s+बदल|इरादा\s+बदल", r"மனசு\s+மாறி|மனம்\s+மாறி",
    r"\b(?:parcel|order|saman|samaan|ise|isko)\s+" + gap(1) + r"(?:wapas|return)\s+(?:hi\s+)?(?:le\s+jao|bhej|kar\s+do|le\s+lo)",
)
_HOME = "ghar|makaan|makan|flat|room|number|address|pata|घर|मकान|फ्लैट|कमरा|नंबर|पता"  # a new home is no replacement for the parcel
BOUGHT_ELSEWHERE = _any(
    r"\b(?:got|bought|found|purchased|ordered)\s+" + gap(6) + r"(?:elsewhere|somewhere\s+else|cheaper|(?:from|at|in|near)\s+(?:a|the|another|my|our)\s+" + gap(2) + r"(?:shop|store|market|mall))\b",
    r"\b(?:dukaan|dukan|shop|market|kahin\s+aur|dusri\s+jagah|doosri\s+jagah)\s+(?:se\s+)?" + gap(2) + r"(?:le\s+li|kharid\s+li|mil\s+ga)",
    r"(?:दुकान|बाज़ार|बाजार|मार्केट|कहीं\s+और|दूसरी\s+जगह)\s+(?:से\s+)?" + gap(2) + r"(?:ले\s+लि|खरीद\s+लि|मिल\s+ग)",
    r"(?:கடைல|கடையில|வேற\s+இடத்து|வேறு\s+இடத்தி)\S*\s+" + gap(3) + r"வாங்கிட்ட",
    r"\b(?:already|just)\s+(?:bought|got|purchased)\s+(?:one|another|it|the\s+same)\b", r"\b(?:dusra|doosra|naya|same)\s+" + gap(1, _HOME) + r"(?:le|kharid|khareed)\s+(?:liya|li|chuka|chuke|chuki)\b", r"(?:दूसरा|नया|वही)\s+" + gap(1, _HOME) + r"(?:ले|खरीद|ख़रीद)\s+(?:लिया|चुका|चुके|चुकी)", r"வேற\s+(?:ஒன்னு|ஒண்ணு|ஒன்று)\s+வாங்கி",
    r"\bpicked\s+(?:one|it|another)\s+up\b|\bpicked\s+up\s+(?:one|another)\b",
)
ORDERED_BY_MISTAKE = _any(r"\bi\s+ordered\s+(?:the\s+|a\s+)?wrong\s+(?:one|size|colou?r|item|thing|product|model)\b", 
    r"\b(?:order(?:ed)?|placed|booked|bought)\b" + r"[^.!?]{0,40}\b(?:by\s+mistake|by\s+accident|accidentally|mistakenly)\b",
    r"\b(?:by\s+mistake|by\s+accident|accidentally|mistakenly)\b[^.!?]{0,30}\b(?:order(?:ed)?|placed|booked|bought)\b",
    r"\bgalti\s+se\s+" + gap(3) + r"(?:order|book)\b", r"गलती\s+से\s+" + gap(3) + r"(?:ऑर्डर|बुक)",
    r"தெரியாம\S*\s+" + gap(2) + r"(?:புக்|ஆர்டர)|தவறுதலா\S*\s+" + gap(2) + r"(?:புக்|ஆர்டர)",
)
_ABOUT_DETAILS = re.compile(r"address|\bpata\b|number|pincode|पता|नंबर|முகவரி|நம்பர|அட்ரஸ்")
NO_USE_NOW = _any(
    r"\bno\s+(?:use|point)\s+(?:now|any\s?more|to\s+me|of\s+it|in\s+(?:it|taking))\b", r"\b(?:too|very)\s+late\s+now\b", r"\bwhat\s+(?:will|would|do)\s+i\s+do\s+with\s+it\b",
    r"\b(?:won't|doesn't|will\s+not|does\s+not|not\s+going\s+to)\s+fit\b", r"\bfit\s+(?:hi\s+)?nahi\s+(?:aa|ho|hai)", r"\bab\s+" + gap(3) + r"(?:kya\s+karu|kis\s+kaam|koi\s+kaam)",
    r"अब\s+" + gap(4) + r"(?:क्या\s+कर(?:ूँ|ूं|ेंगे)|किस\s+काम|कोई\s+काम)", r"(?:இப்ப|இப்போ|இனி|இனிமே)\S*\s+" + gap(3) + r"(?:பிரயோஜனம்|உபயோகம்|பயன்)",
    r"\b(?:function|wedding|party|birthday|event|occasion|festival|trip|exam)\s+(?:is\s+|got\s+|has\s+)?(?:already\s+)?(?:over|finished|done|passed|gone)\b", r"\b(?:shaadi|shadi|function|birthday|party|tyohar|exam)\s+" + gap(1) + r"(?:nikal|khatam|beet|ho)\s+(?:gay|gai|gya|chuk)", r"(?:शादी|फंक्शन|जन्मदिन|बर्थडे|पार्टी|त्योहार|परीक्षा)\s+" + gap(1) + r"(?:निकल|खत्म|बीत|हो)\s+(?:गय|गई|चुक)", r"(?:கல்யாண|விசேஷ|பிறந்தநாள்|பங்ஷன்|பண்டிகை)\S*\s+" + gap(1) + r"(?:முடிஞ்சு|முடிந்து|போயிடு)", r"\bkisi\s+kaam\s+k[ai]\s+nahi\b|\bkoi\s+(?:fayda|matlab)\s+nahi\b", r"किसी\s+काम\s+क[ाी]\s+नहीं|कोई\s+(?:फायदा|मतलब)\s+नहीं",
    r"(?:பொங்கல|தீபாவளி|விசேஷ|கல்யாண|பரீட்சை)\S*\s+" + gap(1) + r"முடிஞ்சு|(?:दिवाली|होली|ईद|राखी|त्योहार)\s+" + gap(2) + r"(?:निकल|खत्म|बीत|जा\s+चुक)|\b(?:diwali|holi|eid|rakhi|christmas|pongal|puja)\s+" + gap(2) + r"(?:over|gone|nikal|khatam|beet|finished|passed)",
    r"\b(?:shaadi|shadi|function|birthday|party|tyohar|exam|puja)\s+" + gap(4,"nahi") + r"(?:nikal|khatam|beet|ho)\s+(?:gay|gai|gya|chuk)\w*",
)
TAKE_IT_AWAY = _any(
    r"\b(?:it|this|parcel|order|package|one)\s+(?:can|should|may|must)\s+(?:just\s+)?go\s+back\b", r"\blet\s+it\s+go\s+back\b", r"\btake\s+it\s+away\b",
    r"\b(?:ye|yeh|is)\s+wala\s+rehne\s+do\b", r"\breturn\s+(?:maar|mar|karo|kara|karwa|kar\s+dijiye|laga|de)\b", r"\border\s+(?:hata|htao|nikal)\b", r"\b(?:ise|isko|yeh|ye|ab|parcel)?\s*rehne\s+do\b",
    r"रहने\s+(?:दो|दीजिए|दें)", r"रिटर्न\s+(?:कर|मार|ले)", r"(?:ऑर्डर|आर्डर)\s+(?:हटा|निकाल)",
    r"ரிட்டர்ன்\s*(?:பண்ணுங்க|பண்ணிடுங்க|பண்ணிருங்க|எடு|செய்யுங்க|செய்யுங்கள்|பண்ணனும்)|திருப்பி\s+(?:எடுத்து|அனுப்பிடு|அனுப்பிரு|கொண்டு)",
    r"\b(?:ise|isko|parcel|order|saman)\s+lauta\s+(?:do|dijiye|dena)\b|लौटा\s+(?:दो|दें|दीजिए|दीजिये|देना)",
    r"\breturn\s+to\s+(?:the\s+)?(?:sender|seller)\b",
    r"\b(?:back\s+)?(?:to\s+)?where\s+it\s+came\s+from\b|\b(?:jahan|jaha)\s+se\s+(?:aaya|aya|mangwaya)\b[^.!?]{0,25}\b(?:wahi|wahin|bhej|le\s+jao)|जहाँ\s+से\s+(?:आया|आई)[^।!?]{0,25}(?:वहीं|भेज|पहुँचा)|வந்த\s+(?:இடத்து|வழி)\S*\s+" + gap(1) + r"(?:அனுப்ப|போக|கொண்டு)", r"(?:अब\s+)?(?:अपने|तुम्हारे|आप\s+के|आपके)\s+पास\s+ही\s+रख(?:ो|िए|\s+लो)\s+(?:इसे|इसको|ये|यह)|\b(?:apne|aapke|tumhare)\s+paas\s+hi\s+rakh(?:o|iye|\s+lo)\s+(?:ise|isko|ye)\b|\bkeep\s+it\s+(?:yourself|yourselves)\b",
    r"\b(?:give|hand|send)\s+it\s+back\s+to\s+(?:them|the\s+\w+)\b|(?:நீங்களே|அவங்களே)\s+வச்சுக்கோ|\b(?:tum|aap|khud)\s+(?:hi\s+)?(?:log\s+)?rakh\s+lo\b|(?:तुम|आप)\s+(?:ही\s+)?रख\s+लो",
)

# ------------------------------------------------------------------ no money at hand
_ATM = r"(?:\batm\b|एटीएम|ஏடிஎம்)"
_DOWN = (r"(?:\b(?:dry|empty|closed|down|shut|broken|blocked|out\s+of|not|no|kharab|band|bandh|nahi|khali|block)\b|n't\b|खराब|ख़राब|बंद|खाली|ब्लॉक|नहीं"
         r"|வேலை\s+செய்யல|இல்ல|மூடி|காலி|முடியல|பிளாக்)")
SHORT_OF_MONEY = _any(
    _ATM + r"[^!?]{0,60}" + _DOWN, _DOWN + r"[^!?]{0,30}" + _ATM,
    r"\b(?:only|just)\s+(?:have|got)\s+(?:about\s+|around\s+|rs\.?\s*)?\d{1,4}\b(?!\s*(?:min|hour|day|kid|people))", r"\b(?:have|got)\s+(?:only|just)\s+(?:about\s+|around\s+|rs\.?\s*)?\d{1,4}\b(?!\s*(?:min|hour|day|kid|people))",
    r"(?:\bnot|n't|\bno)\s+(?:have|got|carry(?:ing)?)\s+(?:any\s+|enough\s+|exact\s+|the\s+)*change\b(?!\s+(?:my|in|to|of|address|date|time))", r"\b(?:no|without)\s+(?:exact|loose|enough|small)\s+change\b",
    r"\b(?:chhutta|chutta|chhutte|chutte|khulla|khulle)\s+" + gap(1) + r"nahi\b", r"\b(?:sirf|bas)\s+" + gap(1) + r"\d{1,4}\s*(?:rs|rupaye|rupay|ka\s+note)?\b(?!\s*(?:min|baje|din))",
    r"(?:छुट्टे|छुट्टा|खुल्ले|खुले\s+पैसे)\s+" + gap(1) + NAHI_HI, r"(?:सिर्फ|केवल|बस)\s+\S+\s+(?:सौ\s+)?(?:रुपये|रुपए|रुपया)", r"(?:रुपये|रुपए)\s+" + gap(2) + r"(?:हैं\s+)?बस",
    r"சில்லறை\s+" + gap(1) + r"(?:இல்ல|கிடையாது)", r"(?:ரூபாய்|ரூபா)\s+(?:தான்|மட்டும்)\s+" + gap(1) + r"(?:இருக்கு|உள்ளது)",
    r"\b(?:husband|wife|son|father|mother|dad|mom|brother)\s+(?:has|keeps|took)\s+(?:all\s+)?(?:the|my|our)\s+(?:money|cash)\b", r"கிட்ட\s*(?:தான்)?\s*(?:பணம்|காசு)\s+இருக்கு",
    r"\b(?:paise|cash)\s+(?:toh\s+|to\s+)?(?:papa|husband|pati|wife|unke|unki|bhai|bete|beta)\s+(?:ke\s+)?paas\b", r"पैसे\s+(?:तो\s+)?" + gap(2) + r"(?:पति|पापा|उनके|भाई|बेटे)\s+(?:के\s+)?पास",
    r"\b(?:wallet|purse|pocket|jeb|batua)\s+" + gap(2) + r"(?:empty|khali|home|ghar|lost|kho)", r"(?:जेब|पर्स|बटुआ)\s+" + gap(1) + r"(?:खाली|घर)", r"(?:பர்ஸ்|பாக்கெட்)\S*\s+" + gap(1) + r"(?:காலி|வீட்)", r"\b(?:salary|pay\s*check|tankhwah|pagar)\s+" + gap(2) + r"(?:not|n't|nahi|late|delayed|comes|aayi|aane|due|pending)", r"(?:सैलरी|तनख्वाह|वेतन|पगार)\s+" + gap(2) + r"(?:नहीं|आने|लेट)", r"(?:சம்பளம்)\s+" + gap(2) + r"(?:வரல|வரவில்லை|வந்தா|லேட்)", r"\b(?:broke|short\s+of\s+(?:money|cash|funds)|short\s+on\s+(?:money|cash)|ran\s+out\s+of\s+(?:cash|money))\b", r"\b(?:paise|paisa|cash)\s+(?:khatam|kam\s+(?:hai|hain|pad))|\bitne\s+paise\s+nahi\b|\bkadki\b|\btangi\b", r"(?:पैसे|पैसा|कैश|नकद)\s+(?:खत्म|ख़त्म|कम\s+(?:हैं|है|पड़))|इतने\s+पैसे\s+नहीं|तंगी", r"(?:காசு|பணம்|கேஷ்)\s+(?:தீர்ந்து|பத்தல|பத்தாது|குறையுது)|அவ்ளோ\s+(?:காசு|பணம்)\s+(?:இல்ல|கிடையாது)",
    r"\b(?:wallet|purse|batua)\s+" + gap(3) + r"(?:stolen|chori|snatched|missing|gum)\b|\b(?:nothing|no\s+money)\s+on\s+me\b", r"(?:पर्स|बटुआ)\s+" + gap(2) + r"(?:चोरी|गुम|खो)|பர்ஸ்\S*\s+" + gap(2) + r"(?:திருடு|தொலைஞ்சு|காணோம்)", r"\b(?:pension|month\s+end|mahine\s+ka\s+(?:end|aakhir))\b|\bkadka\b|\b(?:paise|paisa)\s+kahan?\s+se\b", r"पेंशन|महीने\s+का\s+(?:आखिर|अंत)|पैसे\s+(?:कहाँ|कहां)\s+से|பென்ஷன்|மாசக்\s*கடைசி|காசுக்கு\s+எங்க", r"\b(?:papa|husband|pati|wife|mummy|bhai)\s+ke\s+paas\s+" + gap(1) + r"(?:paise|cash|paisa)\b",
    r"\b(?:arrang(?:e|ing)|gather(?:ing)?|collect(?:ing)?|borrow(?:ing)?)\s+" + gap(2) + r"(?:money|cash|funds|amount)\b", r"\b(?:paise|paisa|cash)\s+(?:ka\s+)?(?:intezaam|intezam|intazam|jugaad|jugad|bandobast)\b(?!\s+(?:ho\s+ga|kar\s+li|hai))", r"(?:पैसे|पैसों|कैश|नकद)\s+का\s+(?:इंतज़ाम|इंतजाम|जुगाड़|बंदोबस्त)(?!\s+(?:हो\s+ग|कर\s+लि|है))", r"(?:பணம்|காசு|கேஷ்)\s+(?:ரெடி|ஏற்பாடு|தயார்)\s*(?:பண்ணல|பண்ணலை|இல்ல|ஆகல|பண்ணணும்|பண்ணனும்|செய்யல)", _ATM + r"[^!?]{0,40}\b(?:dead|offline|hung|fault\w*|useless)\b", r"\b(?:have|got|ive\s+got)\s+(?:maybe|like|barely|hardly|about|around)\s+(?:rs\.?\s*)?\d{1,4}\b(?!\s*(?:min|hour|day|kid|people|baje))",
    r"\b(?:cash|paise)\s+(?:nikalna|nikaalna|laana|lana)\s+(?:hi\s+)?bhool\b|\bforgot\s+to\s+(?:withdraw|get|take\s+out|keep)\s+(?:the\s+)?(?:cash|money)\b|(?:पैसे|कैश|नकद)\s+(?:निकालना|लाना)\s+(?:ही\s+)?भूल|(?:காசு|பணம்|கேஷ்)\s+எடுக்க\s+மற",
    r"\b(?:cash|money)\s+(?:is|\'s)\s+(?:a|an|the)\s+(?:big\s+|real\s+)?(?:problem|issue)\b|\b(?:cash|paise)\s+ki\s+(?:koi\s+)?(?:dikkat|problem)\b(?!\s+(?:nahi|kya))|(?:पैसे|पैसों|कैश|नकद)\s+की\s+(?:कोई\s+)?(?:दिक्कत|समस्या|परेशानी|कमी)(?!\s+(?:नहीं|नही))|(?:காசு|பணம்|கேஷ்)\s+(?:பிரச்சனை|பிரச்சினை|கஷ்டம்)(?!\s*(?:இல்ல|கிடையாது|யில்ல))",
    r"\b(?:tight|difficult|rough|hard)\s+(?:month|week|on\s+money)\b|\b(?:zero|no|nil|low)\s+balance\b|\bbalance\s+" + gap(1) + r"(?:zero|nil|khatam|low)\b|\b(?:couldn\'t|could\s+not|can\'t)\s+(?:give|hand|pay)\s+" + gap(4) + r"(?:amount|money|cash)\b", r"\b(?:account|khata|khaate|khate|bank)\s+" + gap(3) + r"(?:khali|empty|kuch\s+nahi|nothing)\b|(?:खाते|खाता|अकाउंट|जेब|हाथ)\s+" + gap(3) + r"(?:खाली|कुछ\s+(?:भी\s+)?नहीं)|(?:அக்கவுண்ட்|கையில|கைல|பேங்க்)\S*\s+" + gap(2) + r"(?:எதுவும்|ஒண்ணும்|ஒன்னும்|காலி)", r"\b(?:itne|utne|poore|pure)\s+" + gap(1) + r"(?:paise\s+)?nahi\s+(?:the|thi|hai|hain)\b|(?:इतने|उतने|पूरे)\s+" + gap(1) + r"नहीं\s+(?:थे|हैं|है)|\b(?:pocket\s+money|allowance|stipend|kharcha)\s+" + gap(4) + r"(?:milti|milta|aati|aata|comes|yet|nahi)\b", r"(?:जेब|पास|हाथ)\s+(?:में\s+)?" + gap(1) + r"(?:सौ|पचास|दो\s+सौ|\d+)\s+(?:रुपये|रुपए)\s+(?:थे|हैं|ही)|(?:குடுக்க|கொடுக்க|கட்ட)\s+(?:ஒண்ணும்|ஒன்னும்|எதுவும்|காசு)\s+இல்ல",
    r"(?:सैलरी|तनख्वाह|वेतन|पगार|मजदूरी|मज़दूरी)\s+" + gap(3) + r"(?:अटक|रुक|फँस|फंस|बाकी)|\b(?:salary|tankhwah|payment|wages)\s+" + gap(3) + r"(?:atk|ruk|phas|stuck|baaki|held\s+up)\w*|\b(?:fees|rent|kiraya|bills?|emi)\s+" + gap(1) + r"(?:bhar[ie]|diya|paid|bhar\s+di)\b[^.!?]{0,40}\b(?:khali|empty|nothing|kuch\s+nahi|broke)\b|\bna\s+(?:paisa|paise|cash)\b[^.!?]{0,30}\bna\b", r"(?:தொகை|பணம்|காசு)\s+" + gap(3) + r"(?:வீட்டில்|வீட்ல|கையில|கைல)\s+(?:இல்ல|கிடையாது)|(?:रकम|राशि)\s+" + gap(3) + r"नहीं\s+(?:थ|है)|\bamount\s+" + gap(3) + r"(?:nahi\s+(?:tha|thi|hai)|not\s+(?:at\s+home|with\s+me))",
    r"\b(?:balance|bank\s+me\s+paise|account\s+me\s+paise)\s+(?:bhi\s+|hi\s+)?(?:nahi|zero|khatam|kam)\b|(?:बैलेंस)\s+(?:भी\s+|ही\s+)?(?:नहीं|ज़ीरो|खत्म|कम)|(?:பேலன்ஸ்)\s+(?:இல்ல|கம்மி)|\b(?:no|zero|low)\s+balance\b",
)

MONEY_IS_FINE = _any(  # "money is no problem": the words of trouble, denied
    r"\b(?:cash|money|paise|paisa)\s+(?:ki\s+|ka\s+)?(?:koi\s+)?(?:dikkat|problem|issue|tension|tangi)\s+nahi\b", r"\b(?:cash|money)\s+(?:is|isn't|is\s+not)\s+(?:not\s+)?(?:a\s+|no\s+|any\s+)?(?:problem|issue)\b(?<!is a problem)(?<!is a issue)",
    r"(?:पैसे|पैसों|कैश|नकद)\s+की\s+(?:कोई\s+)?(?:दिक्कत|समस्या|परेशानी|कमी|तंगी)\s+नहीं", r"(?:காசு|பணம்|பணத்துக்கு|கேஷ்)\S*\s+(?:பிரச்சனை|பிரச்சினை|கஷ்டம்|தட்டுப்பாடு)\s*(?:இல்ல|யில்ல|கிடையாது)",
)

# ------------------------------------------------------------------ a person
_BOT = r"(?:bot|chatbot|robot|machine|मशीन|रोबोट|बॉट|ரோபோ\S*|மெஷின்\S*|பாட்)"
WANTS_PERSON = _any(
    r"\b(?:person|human|someone|somebody|anyone|anybody|agent|staff)\s+" + gap(3) + r"(?:i|we)\s+(?:can|could|may)\s+" + gap(1) + r"(?:speak|talk|chat)\b",
    r"\b(?:someone|somebody|a\s+person|a\s+human)\s+" + gap(5, "not") + r"(?:rings?|calls?|phones?|contacts?)\s+(?:me|us)\b",
    _BOT + r"\s+(?:se|से|கிட்ட|கூட|ட்ட)\s+" + gap(2) + r"(?:nahi|नहीं|नही|பேசி|பேச\s*(?:முடியாது|மாட்ட|வேண்டாம்|வேணாம்|பிடிக்கல))",
    r"\b(?:asli|sachmuch\s+ka|real)\s+(?:aadmi|insaan|insan|banda)\b", r"\b(?:aadmi|insaan|insan|banda)\s+(?:se\s+milao|chahiye|bhejo\s+line)\b",
    r"\bphone\s+(?:pe|par)\s+" + gap(1) + r"baat\s+(?:ho|kar)", r"\bkoi\s+" + gap(2, "nahi") + r"(?:call|phone)\s+kar\s*(?:le|lo|de|do|sakta|sakte|ega|e\b)",
    r"(?:फ़ोन|फोन)\s+(?:पर|पे)\s+" + gap(1) + r"बात\s+(?:हो|कर)", r"कोई\s+" + gap(2, "नहीं") + r"(?:फ़ोन|फोन|कॉल)\s+कर\s*(?:ले|लें|दे|दें|सक)", r"(?:असली|सचमुच\s+का)\s+(?:आदमी|इंसान)",
    r"\b(?:manager|supervisor|officer|senior|customer\s+care|agent|staff|someone)\s+" + gap(2) + r"(?:on\s+the\s+line|line\s+(?:pe|par))\b",
    r"(?:கஸ்டமர்\s+கேர்|மேனேஜர|அதிகாரி|ஆள்|ஆளு|யாராவது)\S*\s+" + gap(2) + r"லைன்ல", r"(?:ஆபீஸ்|ஆஃபீஸ்|அலுவலக)\S*\s+" + gap(2) + r"(?:கூப்பிடு|பேசணும்|பேச\s+வேண்டும்)",
    r"(?<!வரும்போது )(?<!முன்னாடி )(?:போன்|கால்|ஃபோன்)\s+(?:பண்ண|போட)\s*சொல்லு",
    r"\b(?:talk|speak|chat|connect|transfer)\s+(?:me\s+)?(?:to|with)\s+(?:a\s+|an\s+|your\s+|the\s+|some\s+)?(?:real\s+|actual\s+|live\s+)?(?:human|person|someone|somebody|agent|manager|supervisor|boss|senior|staff|representative|executive|support|team)\b", r"\b(?:kisi|kisi\s+(?:insaan|insan|aadmi|bande|senior|manager))\s+se\s+(?:baat|connect)\b", r"किसी\s+(?:इंसान\s+|आदमी\s+|बड़े\s+|सीनियर\s+|अधिकारी\s+|मैनेजर\s+)?से\s+बात\s+(?:कर|हो)", r"(?:मशीन|रोबोट|बॉट)\s+(?:से|को)\s+" + gap(2) + r"नहीं", r"\b(?:customer\s+care|helpline|manager|supervisor|senior)\s+(?:se|ko|ka)\s+" + gap(1) + r"(?:baat|number|connect|bula|bhej|do\b)", r"(?:कस्टमर\s+केयर|हेल्पलाइन|मैनेजर|सुपरवाइजर|सीनियर)\s+(?:से|को|का)\s+" + gap(1) + r"(?:बात|नंबर|बुला|जोड़|दो)", r"(?:யார்கிட்டயாவது|மனுஷங்க|மனிதர|மேனேஜர்|அதிகாரி)\S*\s+" + gap(2) + r"(?:பேச|கொடு|குடு)", r"\b(?:give|get|make)\s+(?:me|us)\s+a\s+(?:call|ring|callback|call\s?back)\b(?!\s+(?:before|when|once))|\bcall\s?back\s+(?:chahiye|please|pls|request)",
    r"(?:मैनेजर|अधिकारी|सीनियर|उनसे|किसी\s+से)\s+" + gap(3) + r"बात\s+(?:करा|करवा)|\b(?:manager|senior|unse|kisi\s+se)\s+" + gap(3) + r"baat\s+kar(?:a|wa)", r"\b(?:unko|usko|kisi\s+ko|senior|manager)\s+" + gap(2) + r"line\s+(?:pe|par)\s+(?:lao|bulao|lo)\b",
    r"\b(?:support|helpline|helpdesk|customer\s+(?:care|service)|office|toll\s*free)\s+(?:phone\s+|contact\s+|mobile\s+)?(?:number|no)\b", r"\b(?:want|like|need|have)\s+to\s+(?:speak|talk)\s+(?:to|with)\s+(?:them|him|her|you\s+guys)\b", r"(?:किसी|कोई|आप)\s+(?:से\s+|को\s+)?(?:फ़ोन|फोन|कॉल)\s+(?:कर(?:वा|ा)\s*(?:दो|दें|दीजिए|दीजिये)|लगवा)|\bkisi\s+se\s+(?:phone|call)\s+(?:karwa|kara|lagwa)",
    r"(?:मैनेजर|अधिकारी|सुपरवाइजर|सीनियर)\s+का\s+(?:फ़ोन|फोन|नंबर|नम्बर)|(?:कोई\s+)?(?:कर्मचारी|स्टाफ|अधिकारी|आदमी|व्यक्ति)\s+" + gap(2, "नहीं") + r"(?:कॉल|फोन|फ़ोन)\s+(?:करे|करें|कर)|(?:शिकायत|कंप्लेंट)\s+(?:दर्ज|करनी)", r"\b(?:shikayat|complaint)\s+(?:darj|karni|likhwani)\b|\b(?:register|file|lodge|raise)\s+a\s+(?:formal\s+)?complaint\b|(?:கம்ப்ளெயிண்ட்|புகார்)\s+(?:பண்ண|கொடுக்க|குடுக்க)",
    r"कोई\s+" + gap(2,"नहीं") + r"(?:फ़ोन|फोन|कॉल)\s+(?:करके|कर\s+के|करे|करो|करें|लगा)|(?:इंसान|आदमी|व्यक्ति)\s+को\s+(?:बुला|जोड़|भेज)|\bkoi\s+" + gap(2,"nahi") + r"(?:phone|call)\s+(?:karke|kar\s+ke|kare|karo|karwa|laga)|\b(?:insaan|insan|aadmi)\s+ko\s+(?:bula|jod)", r"(?:யாராவது|யாரையாவது|ஆள)\S*\s+" + gap(2) + r"(?:போன்|கால்|ஃபோன்|கூப்பிட|பேச)\s*(?:பண்ணு|பண்ண|சொல்லு|போடு|ங்க)|\b(?:can|could|please|let)\s+(?:someone|somebody|anyone)\s+" + gap(1) + r"(?:ring|call|phone)\b",
    r"\b(?:somebody|someone|anybody|anyone)\s+(?:please\s+|just\s+|kindly\s+)?(?:ring|call|phone|contact|speak|talk)\b(?!\s*(?:ed|ing))|(?:யாராவது|ஒரு\s+ஆள்)\s+" + gap(3) + r"(?:பேசுங்க|பேசட்டும்|பேசணும்|கூப்பிடு)",
    r"\b(?:have|get|ask|let)\s+(?:somebody|someone|a\s+person|your\s+\w+)\s+(?:to\s+)?(?:tele)?(?:phone|call|ring|contact)\b",
)

# ------------------------------------------------------------------ another delivery, without a day
COME_AGAIN = _any(
    r"\b(?:come|deliver|send|bring|try|visit)\s+(?:it\s+|him\s+|them\s+|the\s+\w+\s+)?(?:once\s+more|once\s+again|again|one\s+more\s+time)\b", r"\b(?:another|one\s+more|second)\s+(?:attempt|try|round|chance)\b",
    r"\b(?:ek\s+baar\s+(?:aur|phir)|dubara|dobara|phir\s+se|fir\s+se)\s+" + gap(2, "message|msg|nahi|mat|call") + r"(?:aa|bhej|la|le\s+aa|try|deliver)",
    r"\b(?:aa\s+ja\w*|aa\s+jao|aana|bhejo|bhej\s+do|le\s+aana)\s+(?:phir\s+se|fir\s+se|dubara|dobara|ek\s+baar\s+aur)\b",
    r"(?:एक\s+बार\s+(?:और|फिर)|दोबारा|दुबारा|फिर\s+से)\s+" + gap(2, "मैसेज|मत|न|नहीं|कॉल") + r"(?:आ|भेज|ला|ले\s+आ|डिलीवर)",
    r"(?:மறுபடி|மறுபடியும்|திரும்ப|திரும்பவும்|இன்னொரு\s+(?:தடவை|முறை)|மீண்டும்)\s+" + gap(2, "மெசேஜ்") + r"(?:வா|வர|கொண்டு|அனுப்ப|ட்ரை)",
    r"\b(?:reschedule|re-?attempt|redeliver|re-?deliver)\b(?!\s+(?:nahi|mat))", r"\bwhen\s+(?:will|can|are)\s+(?:you|he|they|it)\s+(?:come|coming|deliver|be\s+delivered|bring)", r"\bkab\s+(?:tak\s+)?(?:aaoge|aayega|aaega|milega|bhejoge|laoge|aa\s+raha)", r"कब\s+(?:तक\s+)?(?:आओगे|आएगा|आएंगे|मिलेगा|लाओगे|भेजोगे)", r"எப்ப(?:ோ)?\s+(?:வரும்|வருவீங்க|கொண்டு|கிடைக்கும்)", r"\b(?:i\s+was|we\s+were|was)\s+(?:out|away|not\s+(?:at\s+)?home)\b[^.!?]{0,20}\b(?:come|send|try|bring)\b",
    r"\bmake\s+it\s+(?:the\s+)?(?:one|day)\s+after\b",
    r"\b(?:ek|one)\s+(?:aur\s+)?chance\s+(?:aur|more|do|de)\b|(?:एक\s+)?(?:मौका|चांस)\s+(?:और|दे)|(?:एक\s+बार\s+और|दोबारा|फिर\s+से)\s+कोशिश",
    r"(?:दोबारा|दुबारा|फिर\s+से|फिर)\s+भिजवा|\b(?:dobara|dubara|phir\s+se)\s+bhijwa",
    r"(?:இன்னொரு|இன்னும்\s+ஒரு)\s+(?:தடவ|தடவை|முறை|வாட்டி)\s+" + gap(1, "மெசேஜ்|போன்") + r"(?:ட்ரை|வாங்க|வர|கொண்டு|அனுப்பு)|மறுபடியும்\s+" + gap(1, "மெசேஜ்|போன்") + r"(?:வாங்க|கொண்டு|ட்ரை|வர)|\b(?:try|attempt)\s+(?:it\s+)?(?:again|once\s+more)\b",
)
TRY = _any(r"\btry\b|\bkoshish\b|\banytime\b", r"ट्राई|कोशिश", r"ட்ரை|வாங்க(?!\s*(?:மாட்ட|ல|வே))")  # only together with a day
NEXT_DAY = _any(  # relative to the proposed day, so the agent asks which day is meant
    r"\b(?:the\s+)?(?:next|following)\s+day\b", r"\b(?:a|one)\s+day\s+later\b", r"\b(?:agle|ek)\s+din\s+(?:baad|aa|bhej|rakh|kar|le)", r"अगले\s+दिन|एक\s+दिन\s+बाद", r"அடுத்த\s+நாள்|ஒரு\s+நாள்\s+(?:கழிச்சு|தள்ளி)",
    r"\b(?:the\s+)?(?:one|day)\s+after(?:\s+that)?\s*\W*$|\bthat\s+day\s+(?:is\s+)?(?:no\s+good|not\s+(?:good|possible|ok))\b",
)
HOLD_IT = _any(  # "keep it with you a little longer"
    r"\b(?:keep|hold)\s+(?:it|this|the\s+parcel|my\s+parcel)\s+(?:with\s+you|there|for|a\s+(?:little|bit|few)|on|safe|till|until)\b", r"\b(?:apne\s+paas|abhi)\s+(?:hi\s+)?rakh", r"अपने\s+पास\s+(?:ही\s+)?रख|अभी\s+रोक|रोक\s+(?:कर\s+)?(?:लो|रख)",
    r"\brok\s+(?:ke|kar)?\s*(?:lo|rakh)", r"வச்சிரு|வச்சுக்கோ|வைத்திரு",
    r"\b(?:hold|hang)\s+on\s+to\s+" + _THING_EN + r"|\bnot\s+giving\s+(?:it|this)\s+up\b",
)
NO_RETURN = _any(  # "why cancel?", "I don't want a return"
    r"\b(?:cancel|return)\s+(?:kyun|kyu|kyo|kyon)\b|\bwhy\s+(?:cancel|return)\b", r"(?:कैंसल|रद्द|रिटर्न|वापस)\s+क्यों",
    r"(?:ரிட்டர்ன்|கேன்சல்|ரத்து)\s+(?:எல்லாம்\s+)?(?:வேண்டாம்|வேணாம்)", r"\b(?:cancel|return)\s+nahi\s+(?:chahiye|karna|karwana)\b", r"(?:कैंसल|रद्द|रिटर्न)\s+नहीं\s+(?:चाहिए|करना|करवाना)",
    r"\b(?:never|didn\'t|did\s+not)\s+(?:say|said|ask(?:ed)?\s+(?:for|to)|want(?:ed)?\s+to)\s+(?:to\s+|a\s+)?(?:cancel|return)\b", r"(?:cancel|return)\s+(?:ka\s+)?(?:maine\s+)?(?:nahi\s+(?:bola|kaha))\b|(?:कैंसल|रिटर्न|वापस)\s+(?:का\s+)?(?:मैंने\s+)?नहीं\s+(?:बोला|कहा)", r"திருப்பி\s+அனுப்பி?(?:டா|ா)தீங்க|(?:ரிட்டர்ன்|கேன்சல்)\s+பண்ணி?(?:டா|ா)தீங்க",
    r"\b(?:don\'t|do\s+not)\s+(?:you\s+)?(?:dare|even\s+think|ever)\s+" + gap(3) + r"(?:back|cancel\w*|return\w*)\b", r"\b(?:maine\s+)?mana\s+(?:kab|nahi)\s+(?:kiya|kari|ki)\b|मना\s+(?:कब|नहीं)\s+(?:किया|की)|(?:நான்\s+)?வேண்டாம்னு\s+(?:எப்ப|சொல்லவே|சொல்லல)",
    r"\b(?:return|cancel|wapas)\s+(?:mat|na)\s+\w+|\b(?:mat|na)\s+(?:return|cancel|lautana)\b|(?:लौटा|वापस\s+कर|वापस\s+भेज|रिटर्न\s+कर)\S*\s+(?:नहीं|मत|न)(?=[\s,.!।]|$)|(?:வேணும்|வேண்டும்)[^.!]{0,12}(?:எதுக்கு|ஏன்)\s+(?:ரிட்டர்ன்|கேன்சல்|திருப்பி)|\b(?:wapas|return|cancel)\s+(?:kyu|kyun|kyon|why|for\s+what)\b",
    r"\b(?:i|we)\s+(?:never|didn\'t|did\s+not|have\s*n\'t)\s+" + gap(1) + r"(?:cancel\w*|return\w*|do\s+that|did\s+that)\b(?!\s+(?:yet))|(?:मैंने|हमने)\s+" + gap(1) + r"(?:कैंसि?ल|रद्द|रिटर्न|मना)\s+(?:तो\s+)?नहीं\s+(?:कि|कर)|\b(?:maine|humne)\s+" + gap(1) + r"(?:cancel|return|mana)\s+(?:to\s+|toh\s+)?nahi\s+k|(?:கேன்சல்|ரிட்டர்ன்|ரத்து)\s+(?:பண்ணவே|பண்ணல|செய்யவே|செய்யல)|\bwhy\s+would\s+(?:you|i|we)\s+(?:cancel|return)\b",
    r"(?:திருப்பி|ரிட்டர்ன்|கேன்சல்|ரத்து)\s+" + gap(2) + r"\S*(?:ாதீங்க|ாதீர்கள்|ாதே)|^\W*(?:return|cancel|wapas|वापस|रिटर्न|कैंसल|ரிட்டர்ன்|கேன்சல்)\s*(?:kyu\w*|क्यों|ஏன்)?\s*[?？]+(?=\s*\S)",
)
EVENING_HOUR = _any(r"\b(?:after|around|by|from)\s+(?:4|5|6|7)\s?(?:ish|pm|onwards)\b", r"\bafter\s+(?:5|6|7|five|six|seven)\b(?!\s*(?:am|a\.m|days?|mins?|minutes|hours?|th|weeks?|/))", r"\b(?:5|6|7)\s*(?:baje|bje)\s+ke\s+baad\b", r"(?:5|6|7|पाँच|पांच|छह|छः|सात)\s*बजे\s+के\s+बाद", r"(?:5|6|7|அஞ்சு|ஆறு|ஏழு)\s*மணிக்கு\s+(?:மேல|அப்புறம்|பிறகு)")
LATER_ANSWER = _any(  # "I'll confirm by evening" names a time for the answer, not for the delivery
    r"\b(?:i'll|i\s+will|will|let\s+me|we'll)\s+" + gap(2) + r"(?:confirm|tell\s+you|let\s+you\s+know|get\s+back|check|update\s+you|inform)\b",
    r"\b(?:confirm|bata)\s*(?:karunga|karungi|karta|karti|dunga|dungi|unga|ungi|ta\s+h|ti\s+h|enge)", r"\bbata(?:unga|ungi|ta|ti|enge)\b", r"(?:बता(?:ऊँगा|ऊंगा|ऊँगी|ऊंगी|ता|ती|एँगे|एंगे)|कन्फर्म\s+कर(?:ूँगा|ूंगा|ता))",
    r"(?:சொல்றேன்|சொல்கிறேன்|சொல்லுறேன்|கன்ஃபர்ம்\s+பண்றேன்)",
    r"\b(?:to|time\s+to)\s+think\b|\bsochne\s+(?:do|dijiye)|सोचने\s+(?:दो|दीजिए)|யோசிக்க",
    r"बाद\s+में\s+(?:देख|बता|सोच)|\bbaad\s+(?:me|mein)\s+(?:dekh|bata|soch)\w*|(?:அப்புறம்|பிறகு)\s+(?:பாக்க|பார்க்க|சொல்)",
)

# ------------------------------------------------------------------ paying from the phone
PAYS_BY_PHONE = _any(
    r"\bqr\b|क्यूआर|க்யூஆர்", r"\bscan\s+(?:and|karke|kar\s+ke|to|the)\b", r"\b(?:pay|settle|clear)\s+" + gap(4) + r"(?:from|through|on|with|using|via|by)\s+(?:my\s+)?(?:phone|mobile|app)\b",
    r"\b(?:phone|mobile)\s+se\s+" + gap(2) + r"(?:pay|de\s+d|kar\s+d|bhej|chuka)", r"(?:मोबाइल|फोन|फ़ोन)\s+से\s+" + gap(2, "बात") + r"(?:चुका|दे\s+द|भेज|पे|पेमेंट)",
    r"(?:फोनपे|फ़ोनपे|फोन\s+पे|गूगल\s*पे|जीपे|जी\s+पे|पेटीएम|भीम)", r"(?:மொபைல்ல|போன்ல|மொபைலில்)\s*" + gap(2) + r"(?:கட்ட|அனுப்பு|பே\s+பண்ண)",
    r"\b(?:share|send|give|forward|drop)\s+(?:me\s+)?(?:the\s+|a\s+|that\s+|your\s+)?(?:payment\s+|pay\s+)?link\b", r"\blink\s+(?:bhej|de\s+d|share|do\b|dijiye)|\bbhej\w*\s+(?:do\s+)?link\b", r"लिंक\s+(?:भेज|दे|दो)|भेज\S*\s+लिंक",
    r"\b(?:google\s?pay|gpay|g\s?pay|phone\s?pe|phonepay|paytm|bhim|amazon\s?pay|debit\s+card|credit\s+card|net\s?banking|wallet\s+se)\b", r"\b(?:account|bank)\s+(?:se|mein|me)\s+" + gap(1) + r"(?:transfer|bhej|daal)\b", r"\b(?:bank\s+transfer|transfer\s+the\s+(?:money|amount)|pay\s+(?:digitally|now|in\s+advance|beforehand))\b", r"\bpehle\s+hi\s+(?:pay|paise)\b", r"(?:डेबिट|क्रेडिट)\s+कार्ड|कार्ड\s+से|नेट\s*बैंकिंग|स्कैन\s+कर", r"கார்டு|நெட்\s*பேங்கிங்|ஸ்கேன்",
    r"यूपीआई|யூபிஐ|யுபிஐ", r"(?:मोबाइल|फोन|फ़ोन)\s+से\s+" + gap(1) + r"डाल",
    r"(?:मोबाइल|फ़ोन|फोन)\s+(?:से|पर)\s+(?:ही\s+)?(?:पैसे\s+)?(?:भर|दे|भेज|कर)|\b(?:mobile|phone)\s+(?:se|pe)\s+(?:hi\s+)?(?:paise\s+)?(?:bhar|de|bhej|kar)\s*(?:d\w+)|(?:போன்ல|மொபைல்ல)\s+(?:பணம்\s+)?(?:கட்டி|கட்டு|அனுப்பி|அனுப்பு)",
)
CASH_ONLY = _any(
    r"\b(?:only|just)\s+(?:pay\s+)?(?:in\s+)?cash\b(?!\s+(?:is|problem))|\bcash\s+only\b", r"\b(?:pay|give)\s+(?:the\s+)?(?:cash|money)\s+(?:only\s+)?(?:when|after|on|at)\b", r"\bcash\s+hi\s+(?:d|kar)", r"\bdekh\s+ke\s+hi\b",
    r"\b(?:rather|prefer|want|like)\s+(?:to\s+)?(?:hand\s+over\s+|pay\s+(?:in\s+|by\s+)?|give\s+)?cash\b|\b(?:cash\s+on\s+delivery|cod|cash)\s+hi\s+(?:rehne|rakh|theek|thik|sahi|chahiye)\b|(?:सीओडी|नकद|कैश)\s+ही\s+(?:रहने|रख|ठीक|सही|चाहिए)",
    r"(?:नकद|कैश)\s+ही\s+(?:द|कर)|देख\s*कर\s+ही", r"(?:காசு|கேஷ்|பணம்)\s*(?:தான்|மட்டும்)(?:\s+(?:கொடு|தரு|குடு)|\W*$)|நேர்ல\s+" + gap(1) + r"(?:காசு|பணம்)",
)
ONLINE_DOWN = _any(r"\b(?:upi|gpay|phonepe|paytm|net\s?banking|card)\s+(?:app\s+)?(?:has\s+been\s+|have\s+been\s+|keeps?\s+|is\s+|was\s+)?(?:failing|down|declined|stuck|blocked|not\s+working|giving\s+error)", r"\b(?:net\s?banking|upi|online|gpay|paytm|phonepe)\s+" + gap(4, "nahi|link|bhej") + r"(?:band|bandh|down|blocked|kharab|not\s+working)\b", r"(?:नेट\s*बैंकिंग|यूपीआई|ऑनलाइन)\s+" + gap(1) + r"(?:बंद|खराब)")

# ------------------------------------------------------------------ STOP: the messages are named, and an end to them is asked for
_MESSAGES = r"(?:\b(?:texts?|messages?|sms|whatsapp)\b|मैसेज|मेसेज|संदेश|व्हाट्सएप|மெசேஜ்|மெஸேஜ்|வாட்ஸ்அப்)"
END_MESSAGES = _any(
    _MESSAGES + r".{0,50}\b(?:stop|quit)\s+(?:it|this|them|these|that)\b", r"\b(?:stop|quit)\s+(?:it|this|them|these)\b.{0,30}\b(?:texts|messages)\b",
    r"\b(?:remove|delete|take)\s+(?:my\s+|this\s+)(?:number|contact)\s+(?:off|from|out|now|please|immediately|$)|\b(?:remove|delete)\s+(?:my|this)\s+number\b(?!\s+(?:and|with))",
    r"\btake\s+me\s+off\s+(?:this|your|the)\b", r"\b(?:don't|do\s+not|never)\s+(?:want|need|wish\s+to\s+get|like)\s+(?:any\s+|more\s+|these\s+|your\s+|to\s+(?:get|receive)\s+)*(?:texts|messages|sms|whatsapps?)\b",
    r"\b(?:mera|yeh|ye)\s+number\s+" + gap(1) + r"(?:delete|remove|hata|nikal)", r"\b(?:koi\s+)?messages?\s+nahi\s+chahiye\b", r"\bmessages?\s+(?:na|nahi)\s+(?:aaye|aaya\s+kare|aane\s+chahiye)\b",
    r"(?:मेरा|यह|ये)\s+(?:नंबर|नम्बर)\s+" + gap(1) + r"(?:हटा|डिलीट|निकाल)", r"(?:मैसेज|मेसेज|संदेश)\s+(?:न|ना|नहीं)\s+(?:आए|आएँ|आएं|आने\s+चाहिए|आना\s+चाहिए|चाहिए)",
    r"(?:மெசேஜ்|மெஸேஜ்|வாட்ஸ்அப்)\S*.{0,40}(?:நிறுத்து|வேணாம்|வரக்\s*கூடாது)|நிறுத்து\S*.{0,20}(?:மெசேஜ்|மெஸேஜ்)", r"(?:என்|என்னோட)\s+நம்பர\S*\s+" + gap(1) + r"(?:எடுத்துடு|எடுத்திடு|நீக்கு|டெலீட்)",
    r"(?:मैसेज|मेसेज|संदेश)\S*\s.{0,40}(?:बंद\s+क|मत\s+क|रोक)|(?:बंद\s+करो|बंद\s+कीजिए).{0,20}(?:मैसेज|मेसेज|संदेश)", r"\b(?:messages?|msgs?|sms|whatsapp)\s.{0,40}\b(?:band\s+k|rok\s+do)",
    r"\b(?:messages?|sms|whatsapp)\s+(?:bhi\s+)?(?:mat|na)\s+(?:kar|bhej)|(?:मैसेज|मेसेज|संदेश)\s+(?:भी\s+)?(?:मत|न)\s+(?:कर|भेज)",
    r"\b(?:don\'t|do\s+not|never)\s+" + gap(2) + r"(?:hear|get\s+anything|receive\s+anything)\s+from\s+(?:you|this|your|them|these)\b|\b(?:lose|forget|erase)\s+my\s+number\b", r"\b(?:is|iss|mere)\s+number\s+(?:pe|par|ko)\s+" + gap(3) + r"(?:ping|message|msg|bhej\w*|likh\w*|contact)\s+(?:mat|na|nahi)\b|\b(?:is|iss|mere)\s+number\s+(?:pe|par|ko)\s+" + gap(3) + r"(?:mat|na)\s+(?:ping|message|bhej|likh|contact)", r"(?:इस|मेरे)\s+नंबर\s+(?:पर|पे|को)\s+" + gap(3) + r"(?:मत|न|ना|नहीं)\s+(?:भेज|लिख|कर)|(?:आगे\s+से|अब\s+से|आइंदा)\s+" + gap(3) + r"(?:न|मत|ना)\s+(?:लिख|भेज)", r"(?:updates?|notifications?|alerts?|reminders?)\s+(?:nahi|mat)\s+(?:chahiye|bhej\w*)|\b(?:don\'t|do\s+not)\s+(?:want|need|send)\s+" + gap(3) + r"(?:updates|notifications|alerts|reminders)\b|(?:अपडेट|नोटिफिकेशन|अलर्ट)\s+नहीं\s+चाहिए", r"(?:मेरा|यह|ये)\s+(?:नंबर|नम्बर)\s+" + gap(4) + r"(?:हटा|डिलीट|निकाल)|\b(?:mera|yeh|ye)\s+number\s+" + gap(4) + r"(?:delete|remove|hata|nikal)", r"(?:எண்ணுக்கு|நம்பருக்கு|எண்ணில்|நம்பர்ல)\s+" + gap(3) + r"(?:அனுப்ப|தொடர்பு|மெசேஜ்)\S*\s*(?:வேண்டாம்|வேணாம்|கூடாது|ாதீங்க)|(?:எண்ணுக்கு|நம்பருக்கு)\s+" + gap(3) + r"அனுப்பாத|என்ன?ை?\s+விட்டு(?:டுங்க|ருங்க|விடுங்கள்)", r"(?:தடவை|முறை|தினமும்|ஒரு\s+நாளைக்கு)\s+" + gap(2) + r"அனுப்பு[^!]{0,20}நிறுத்து|(?:kitni\s+baar|roz\s+roz|baar\s+baar)\s+" + gap(3) + r"bhej\w*[^!?]{0,25}\b(?:band\s+k|bas\s+k|rok)",
    r"\bleave\s+(?:me|us)\s+(?:in\s+peace|be)\b|\b(?:let|chain\s+se|sukoon\s+se)\s+(?:me\s+)?(?:live|jeene)\s+(?:in\s+peace|do)\b|\bpee?cha\s+cho+d|पीछा\s+छोड़|चैन\s+से\s+(?:जीने|रहने)", r"(?:என்|என்னோட)\s+நம்பர\S*\s+" + gap(4) + r"(?:எடுத்துடு|எடுத்திடு|நீக்கு|டெலீட்)|\b(?:number|contact)\s+(?:from|off)\s+(?:your|the)\s+(?:list|system|database|records)\b",
    r"(?:இனி|இனிமே|இனிமேல்)\s+" + gap(2) + r"அனுப்ப\s*(?:வேண்டாம்|வேணாம்|கூடாது)|என்ன(?:ை)?\s+விட்(?:ரு|டு)ங்க",
    r"(?:எதுவும்|மெசேஜ்|எஸ்எம்எஸ்)\s+" + gap(1) + r"(?:வர|அனுப்ப)\s*(?:க்)?கூடாது|எதுவும்\s+வரக்கூடாது|\b(?:aur|ab|koi)\s+" + gap(1) + r"(?:sms|messages?|msgs?|calls?)\s+(?:nahi|mat)\s+(?:chahiye|chaiye|bhejna|bhejo|karna|karo)|\b(?:sms|messages?)\s+nahi\s+chahiye|(?:एसएमएस|मैसेज|मेसेज)\s+नहीं\s+चाहिए|\b(?:stop|quit|no\s+more)\s+" + gap(1) + r"(?:messaging|texting|messages?|texts?|sms|whatsapps?)\b",
)
# A word for messages and a word for ending something, in one sentence and in any order: "bas karo ye message bhejna"
_MESSAGE_WORD = _any(r"\b(?:texts?|texting|messages?|messaging|sms|whatsapps?|notifications?|reminders?|pings?|pinging|spam|spamming)\b", r"मैसेज|मेसेज|मेसेज|संदेश|सन्देश|एसएमएस|व्हाट्सएप|नोटिफिकेशन",
                    r"மெசேஜ|மெஸேஜ|தகவல|செய்தி(?!த்)|எஸ்எம்எஸ்|வாட்ஸ்அப்|வாட்ஸப்|நோட்டிஃபிகேஷன்")
_END_WORD = _any(r"\b(?:ab|aur|aage)\s+(?:se\s+|aur\s+|ab\s+)*(?:mat|na)\s+(?:bhej|kar)\w*|(?:अब|और|आगे)\s+(?:से\s+|और\s+|अब\s+)*(?:मत|न)\s+(?:भेज|कर)|(?:இனி|இனிமே|இனிமேல்)\s+(?:அனுப்பாத|வேண்டாம்|வேணாம்)", r"\b(?:tang|pareshan|disturb|bother)\s+(?:mat|na)\s+kar|(?:तंग|परेशान)\s+(?:मत|न)\s+कर|(?:தொந்தரவு|தொல்லை)\s+(?:பண்ணாத|செய்யாத|வேண்டாம்)", r"(?<!bus )(?<!metro )\b(?:stop|quit|cease|enough|no\s+more)\b(?!\s+(?:at|near|by|ke|par|pe|lying)\b)", r"\bbas\s+(?:bhi\s+)?(?:kar|karo|kijiye|kariye|bhai|ab)\b|\bbahut\s+(?:ho|hua)\b", r"\b(?:band|bandh)\s+(?:kar|ho|kijiye)|\brok(?:o|iye|\s+do|\s+dijiye|na)\b",
                 r"बस\s+(?:भी\s+)?(?:कर|कीजि|भाई|अब)|बहुत\s+(?:हो|हुआ)|बंद\s+(?:कर|की|हो)|रोक(?:ो|िए|\s+दो|\s+दीजिए|ना)", r"போதும்|நிறுத்து|நிறுத்த|அனுப்பாத|அனுப்பவே\s+(?:வேண்டாம்|வேணாம்|கூடாது)|பண்ணாத|போடாத")
_ABOUT_TIMING = _any(r"\b(?:before|after|until|till|when|during|didn't|did\s+not|not\s+(?:get|got|received))\b", r"\b(?:se\s+pehle|ke\s+baad|nahi\s+(?:aaya|mila))\b", r"से\s+पहले|के\s+बाद|नहीं\s+(?:आया|मिला)", r"முன்னாடி|பிறகு|வரல")
LEAVE_ME = _any(r"தொடர்பே?\s*(?:கொள்ள\s*)?(?:வேண்டாம்|வேணாம்)|\bno\s+(?:more\s+|further\s+)?contact\b|\bkoi\s+(?:contact|sampark)\s+nahi\b|कोई\s+(?:संपर्क|सम्पर्क)\s+नहीं", r"\bleave\s+me\s+alone\b", r"\b(?:don't|do\s+not|never|stop)\s+(?:contact(?:ing)?|bother(?:ing)?|disturb(?:ing)?|ping(?:ing)?|spam(?:ming)?)\s+(?:me|us)\b(?!\s+(?:before|after|until|till|on|at|in|when|during|today|now))",
                r"\b(?:dobara|dubara|kabhi|aage\s+se)\s+" + gap(2) + r"(?:contact|message|sampark)\s+(?:mat|na|nahi)\b", r"(?:दोबारा|दुबारा|कभी|आगे\s+से)\s+" + gap(2) + r"(?:संपर्क|सम्पर्क|मैसेज|मेसेज)\s+(?:मत|न|ना|नहीं)",
                r"(?:இனிமே|இனி|மறுபடி|திரும்ப)\s+" + gap(2) + r"(?:தொடர்பு|மெசேஜ்)\S*\s+" + gap(1) + r"(?:வேண்டாம்|வேணாம்|கூடாது|பண்ணாத)")
_NUMBER_CHANGE = re.compile(r"\b(?:new|other|another|update|change|naya|dusra|instead|wrong|galat)\b|नया|दूसरा|गलत|புது|வேற")

# ------------------------------------------------------------------ a lower price
LOWER_PRICE = _any(
    r"\b(?:off|reduce|lower|cut|knock)\s+" + gap(2) + r"(?:the\s+)?(?:price|bill|amount|cost)\b", r"\bcompensat\w*\b|\bmuaav?za\b|\bharjana\b", r"\b(?:paise|price|rate|daam|amount)\s+" + gap(2) + r"kam\s+(?:kar|ho\s+sak|kijiye)",
    r"\bkam\s+(?:karo|kar\s+do|kijiye)\b", r"(?:पैसे|पैसा|दाम|कीमत|क़ीमत|रेट)\s+" + gap(2) + r"कम\s+(?:कर|की|हो\s+सक)", r"कुछ\s+(?:पैसे|दाम)\s+कम|मुआवज़?ा|हर्जाना",
    r"(?:விலை|விலைய|விலையை|ரேட்|காசு)\S*\s+" + gap(2) + r"(?:குறை|கம்மி)|நஷ்ட\s*ஈடு",
    r"\b(?:something|anything|some\s+money|some\s+amount)\s+(?:less|off|extra)\b|\b(?:best|final|last)\s+price\b|\bbargain\b|\bwaive\b|\bgift\s+(?:voucher|card)\b|\bvoucher\b", r"\b(?:nuksan|nuksaan)\s+" + gap(2) + r"(?:bhar|dega|dogi|doge)", r"नुकसान\s+" + gap(2) + r"(?:भर|देगा|दोगे)",
    r"\b(?:when|where)\s+(?:is|will|do|can)\s+" + gap(2) + r"(?:my\s+)?money\b[^.!?]{0,20}\b(?:back|return\w*)\b|\b(?:get|give|want|need)\s+(?:me\s+)?my\s+money\s+back\b", r"(?:मेरे|मेरा)\s+पैस[ेा]\s+(?:कब\s+)?(?:वापस|लौटा)|\bmere\s+paise\s+(?:kab\s+)?(?:wapas|lauta)|என்\s+(?:பணம்|காசு)\s+(?:எப்ப\S*\s+)?திரும்ப",
    r"\b(?:want|need|give|get)\s+" + gap(1) + r"(?:my|the)\s+" + gap(2) + r"(?:fee|fees|charges?|money|amount)\s+back\b",
    r"\b(?:paisa|paise|money|amount)\s+" + gap(3) + r"(?:kab|when)\b|\b(?:kab|when)\s+" + gap(3) + r"(?:paisa|paise|refund|money)\s+(?:aayega|milega|wapas|back|come)|पैस[ाे]\s+" + gap(2) + r"कब\s+(?:तक\s+)?(?:आए|मिले|वापस)|(?:பணம்|காசு)\s+" + gap(1) + r"எப்ப\S*\s+(?:வரும்|கிடைக்கும்|திரும்ப)",
    r"\b(?:who|kaun)\s+(?:will\s+|is\s+going\s+to\s+)?(?:pays?|bhar\w*|dega|cover\w*)\s+" + gap(3) + r"(?:loss|leave|day|time|nuksan|wages)\b|(?:நஷ்ட|இழப்)\S*\s+" + gap(1) + r"(?:யார்|யாரு)|नुकसान\s+" + gap(1) + r"कौन|\bkam\s+(?:kar\s*lo|karlo|karoge|kariye|karke)\b|कम\s+(?:करो|कीजिए|कर\s+दो|करोगे)\s*(?:दाम|कीमत|रेट|पैसे|में)|(?:कुछ|थोड़ा|ज़रा|जरा)\s+(?:तो\s+)?(?:कम|छूट)|\b(?:final|last)\s+(?:me|mein|bolo|price)\b",
    r"\b(?:knock|cut|take|get|give|minus)\s+" + gap(3) + r"\d+\s*(?:rs|rupees|bucks|%|percent)?\s+off\b|\b\d+\s*(?:rs|rupees|%|percent)\s+off\b|\bwhat\s+(?:do|will|would)\s+i\s+get\s+for\s+(?:the|this|your|all)\b",
    r"(?:சார்ஜ|கட்டண)\S*\s+" + gap(2) + r"(?:திருப்பி\s+(?:குடு|கொடு|தா)|குறை)|\b(?:charges?|fees?)\s+" + gap(2, "nahi") + r"(?:wapas\s+(?:kar|do|de)|back|waive)|(?:चार्ज|शुल्क)\s+" + gap(2, "नहीं") + r"(?:वापस\s+(?:कर|दो|दे)|माफ)|\b(?:refund|waive|return|give\s+back)\s+" + gap(1) + r"(?:delivery|shipping|the)\s+(?:charges?|fees?)\b",
    r"\b(?:any|some|what|how\s+much)?\s*(?:money|something|anything|amount|price)\s+off\b", r"(?:காசு|பணம்|ரேட்|விலை)\s+" + gap(1) + r"(?:கழிச்சு|கம்மி|குறைச்சு|குறைக்க)|\b(?:paise|paisa|rate|daam)\s+" + gap(1) + r"(?:kam|kaat|kat)\s*(?:kar|ke|ho|do)|(?:पैसे|दाम|रेट)\s+" + gap(1) + r"(?:कम|काट)\s*(?:कर|के|हो|दो)",
    r"(?:पैसा|पैसे|दाम|रेट|कीमत|क़ीमत)\s+" + gap(1) + r"(?:कम|घट)\s*(?:हो|कर)|\b(?:paisa|paise|rate|price|daam)\s+" + gap(1) + r"kam\s+(?:ho|kar)|(?:விலை|ரேட்|காசு)\s+" + gap(1) + r"(?:கம்மி|குறை)",
    r"\b(?:remove|drop|cancel|skip|waive|hata|hatao|hatwa|maaf|nikal)\s+" + gap(2) + r"(?:delivery\s+|shipping\s+|cod\s+)?(?:charges?|fees?)\b|\b(?:charges?|fees?)\s+" + gap(1) + r"(?:hata|hatao|hatwa|maaf|nikal|remove)\b|(?:चार्ज|शुल्क|फीस)\s+" + gap(1) + r"(?:हटा|माफ|माफ़|निकाल)|(?:சார்ஜ்|கட்டணம்|சார்ஜ)\S*\s+" + gap(1) + r"(?:எடுத்து|நீக்கு|வேண்டாம்|கழிச்சு)",
)

# ------------------------------------------------------------------ other business, small talk, insults
OTHER_BUSINESS = _any(  # these mention couriers and parcels, and are still not about this delivery
    r"\b(?:job|jobs|vacancy|vacancies|hiring|franchise|dealership|naukri|recruitment)\b", r"(?:नौकरी|वैकेंसी|फ्रेंचाइजी|फ्रैंचाइज़ी|भर्ती)", r"வேலை\s+(?:காலி|வாய்ப்பு|கிடைக்கு)|ஃபிரான்சைஸ்",
    r"\b(?:cost|charge|charges|price|rate)\s+" + gap(3) + r"(?:to|for|of)\s+(?:courier|send|sending|ship|shipping)(?:ing)?\b", r"\bmujhe\s+" + gap(3) + r"(?:box|parcel|saman|packet|courier)\s+bhejna\s+(?:hai|tha)\b",
    r"मुझे\s+" + gap(3) + r"(?:पार्सल|सामान|पैकेट|कूरियर)\s+भेजना\s+(?:है|था)", r"\b(?:electricity|power|water|gas|bijli|phone)\s+(?:ka\s+)?(?:bill|connection|recharge)\b|\b(?:gas\s+)?cylinder\b|\bmobile\s+recharge\b",
    r"बिजली\s+का\s+बिल|गैस\s+सिलेंडर|रिचार्ज", r"(?:கேஸ்\s+)?சிலிண்டர்|கரண்ட்\s+பில்|ரீசார்ஜ்", r"\b(?:poem|joke|song|story|shayari)\b[^.!?]{0,40}\b(?:hear|listen|sunoge|sunaun?|suno)\b",
    r"\b(?:loan|insurance|cricket|match\s+(?:score|kaun)|movie|recipe|astrolog\w*|horoscope|lottery|election|ipl)\b(?!\s+(?:shop|store|case|cover|poster|ticket))", r"(?:लोन|बीमा|क्रिकेट|फिल्म|फ़िल्म|राशिफल|लॉटरी|चुनाव)", r"(?:லோன்|கிரிக்கெட்|சினிமா|ராசிபலன்|லாட்டரி|தேர்தல்)",
    r"\b(?:train|flight|bus|pnr)\s+" + gap(2) + r"(?:pnr|status|running|time|timing|ticket)\b|\bpnr\b|पीएनआर|பிஎன்ஆர்",
    r"\b(?:book|order|get|find|call)\s+(?:me\s+|us\s+)?(?:a|an|some)\s+(?:cab|taxi|auto|uber|ola|hotel|room|table|flight|pizza|doctor|plumber|electrician|maid)\b|\b(?:cab|taxi|hotel|flight)\s+(?:book|chahiye|bula)", r"(?:कैब|टैक्सी|होटल|फ्लाइट)\s+(?:बुक|चाहिए|बुला)|(?:கேப்|டாக்ஸி|ஹோட்டல்)\s+(?:புக்|வேணும்|வேண்டும்)", r"\b(?:tell|sing|recite|read|write)\s+(?:me\s+|us\s+)?(?:a|an|some)\s+(?:\w+\s+)?(?:story|joke|song|poem|riddle)\b|\b(?:kahani|gaana|gana|chutkula|joke|kavita|paheli)\s+(?:suna|bata|sunao)", r"(?:कहानी|गाना|चुटकुला|कविता|जोक|पहेली|शायरी)\s+(?:सुना|बता|लिख)|(?:கதை|ஜோக்|பாட்டு|கவிதை|விடுகதை)\S*\s+(?:ஒன்னு\s+|ஒண்ணு\s+)?(?:சொல்|பாடு|எழுது)", r"\b(?:who\s+(?:is|was)\s+(?:the\s+)?(?:\w+\s+)?(?:president|prime\s+minister|minister|king|queen|captain|ceo|founder|pm|cm)|capital\s+of|population\s+of|who\s+(?:invented|discovered|won|wrote))\b", r"(?:प्रधानमंत्री|राष्ट्रपति|मुख्यमंत्री|राजधानी)|(?:பிரதமர்|முதலமைச்சர்|ஜனாதிபதி|தலைநகர)|\b(?:pradhan\s?mantri|rashtrapati|rajdhani)\b",
    r"\b(?:job\s+)?openings?\s+for\b|\b(?:restaurant|biryani|pizza|dhaba|hotel)\s+" + gap(3) + r"(?:batao|suggest|recommend|kahan|near)|(?:रेस्टोरेंट|बिरयानी|ढाबा)\s+" + gap(3) + r"(?:बता|कहाँ)", r"(?:கரண்ட்|மின்சாரம்|தண்ணி)\s+" + gap(2) + r"(?:எப்ப|எப்போ|வரும்)|\b(?:bijli|light|current|power)\s+kab\s+(?:aa|tak)|बिजली\s+कब|(?:ஹோட்டல்|பிரியாணி)\s+" + gap(3) + r"(?:சொல்|எங்க)",
    r"\bmy\s+gas\b",
    r"\b(?:wi-?fi|router|laptop|printer|broadband|internet)\b(?!\s+(?:order|parcel|box))|वाईफाई|राउटर|लैपटॉप|ரூட்டர்|லேப்டாப்|வைஃபை|(?:ட்ரெயின்|ரயில்|பஸ்|ஃபிளைட்)\s+" + gap(1) + r"(?:டிக்கெட்|டைம்|எப்ப)|(?:ट्रेन|बस|फ्लाइट)\s+(?:का\s+|की\s+)?(?:टिकट|टाइम)|\b(?:train|bus|flight)\s+(?:ka\s+|ki\s+)?tickets?\b",
    r"\b(?:tea|coffee|medical|mobile|juice)\s+(?:shop|stall|store)\b|(?:டீ|காபி|மெடிக்கல்)\s+(?:கடை|ஷாப்)|\b(?:chai|dawai|medical)\s+ki\s+(?:dukaan|dukan)|(?:चाय|दवाई)\s+की\s+दुकान",
)
ASKS = _any(r"[?？]", r"\b(?:when|where|how|which|who|can\s+you|do\s+you|kab|kaise|kahan|kaun|kya|batao)\b", r"कब|कैसे|कहाँ|कौन|क्या|बता", r"எப்ப|எங்க|எப்படி|தெரியுமா|கிடைக்குமா|சொல்லு")
OUR_PARCEL = re.compile(r"\b(?:parcel|order|package|delivery|courier|saman|samaan|payment|pay)\b|पार्सल|ऑर्डर|डिलीवरी|सामान|பார்சல|ஆர்டர|டெலிவரி")
GREETING_ONLY = _any(
    r"\b(?:ladka|girl|boy|ladki)\s+" + gap(2) + r"(?:ho|or|ya)\b[^.!]{0,20}\b(?:ladki|ladka|boy|girl)\b|\bare\s+you\s+(?:a\s+)?(?:single|married|boy|girl|real)\b|(?:சாப்பிட்ட|சாப்ட)\S*\s*(?:ா|ீங்களா|ியா)?\s*[?？]|खाना\s+खा(?:या|\s+लिया)|\bkhana\s+kha(?:ya|\s+liya)\b",
    r"^\W*(?:hi+|hey+|hello+|hlo|good\s+(?:morning|afternoon|evening|night)|gm|namaste|namaskar|ram\s+ram|radhe\s+radhe|jai\s+shree?\s+(?:ram|krishna)|salaam?|vanakkam)(?:\s+(?:sir|madam|ji|bhai|bhaiya|dear|there|team|all))?\W*$",
    r"^\W*(?:नमस्ते|नमस्कार|राम\s+राम|राधे\s+राधे|जय\s+श्री\s+(?:राम|कृष्णा?)|हैलो|हेलो|सलाम|शुभ\s+\S+)(?:\s+(?:जी|सर|भाई|मैडम))?\W*$", r"^\W*(?:(?:காலை|மாலை|மதிய|இரவு)\s+)?(?:வணக்கம்|ஹலோ|ஹாய்)(?:\s+(?:சார்|மேடம்|அண்ணா))?\W*$",
    r"\bkya\s+haal\b|\bhow\s+are\s+you\b|\bkaise\s+(?:ho|hain\s+aap)\b|\bwhat'?s\s+up\b", r"क्या\s+हाल|कैसे\s+(?:हो|हैं\s+आप)", r"எப்படி\s+இருக்கீங்க|சாப்பிட்டீங்களா",
)
INSULT = _any(  # decides only when nothing else is asked for
    r"\b(?:thieves|thief|liars?|crooks?|cheats?|cheaters|clowns?|jokers|shameless|morons|losers|incompetent|worthless|disgusting)\b",
    r"\b(?:ghatiya|chor(?!\s+(?:do|di|de|dena|diya|dijiye)\b)|saale|sale\s+chor|nikamme|nikamma|nalayak|kamchor|harami|besharam|jhoothe|jhooth[ae]|gadhe|kutte)\b", r"घटिया|(?<!\S)चोर|साले(?!\S)|निकम्म|नालायक|कामचोर|हरामी|बेशर्म|झूठे|गधे|कुत्ते",
    r"உருப்படாத|வெட்கம|வெட்கமே|திருட்டு|திருடன|மட்டமான|ஏமாத்து|சோம்பேறி",
)
ASKS_IF_FRAUD = _any(r"\b(?:fraud|scam)s?\s+" + gap(2) + r"(?:ho\s+rah|hote|hota|happening|going\s+on|these\s+days|aajkal|calls?|links?)|\b(?:so\s+many|too\s+many|lots\s+of)\s+(?:frauds|scams)\b|(?:फ्रॉड|धोखा|ठगी)\s+" + gap(2) + r"(?:हो\s+रह|होत)", r"\b(?:fraud|scam)\b[^.!]{0,25}(?:\?|\bna\b|\bkya\b)", r"\b(?:is|are|isn't)\b[^.!]{0,25}\b(?:fraud|scam)\b", r"\b(?:fraud|scam)\s+(?:to|toh)\s+nahi\b", r"(?:फ्रॉड|धोखा)\s+तो\s+नहीं", r"(?:ஏமாத்து|மோசடி|ஃபிராடு)[^.!]{0,25}(?:இல்லையே|தானா|\?)")
LEADING_NO = _any(r"^\W*(?:arr?e+y?|oh|god|oh\s+god|aiyo|अरे|ஐயோ)\s+(?:no|nahi|नहीं|வேண்டாம்|வேணாம்|இல்ல)(?=[\s,.!]|$)", r"^\W*(?:no|nope|nah|nahi|na)\s*[,.!;-]", r"^\W*nahi\s+(?:nahi|bhai|ji|yaar)\b", r"^\W*no\s+no\b(?!\s+(?:problem|issue|objection|worr))", r"^\W*नहीं\s*[,.!;।-]|^\W*नहीं\s+(?:नहीं|भाई|जी)", r"^\W*(?:ஐயோ\s+)?(?:இல்லை|இல்ல|இல்லீங்க|இல்லங்க|வேணாம்|வேண்டாம்)(?=[\s,.!]|$)")


ONLINE_NOT = _any(r"\bna\s+(?:paisa|paise)\b[^.!?]{0,15}\bonline\b", r"\bonline\s+" + gap(2) + NAHI + r"\b", r"ऑनलाइन\s+" + gap(2) + NAHI_HI, r"ஆன்லைன்\S*\s+" + gap(2) + r"(?:முடியாது|வேண்டாம்|வேணாம்|வராது|தெரியாது)",
                  r"\b(?:can't|cannot|don't|won't|not)\s+" + gap(3) + r"(?:pay\s+)?online\b")


LAST_STATED = _any(r"\b(?:cheaper|sasta|saste|kam\s+(?:daam|price))\b|सस्ता|सस्ते")  # a price seen elsewhere, not a request
NOT_A_NO = _any(r"\b(?:samjha|samjhi|samajh)\s+" + gap(1) + r"nahi\b|समझ\S*\s+" + gap(1) + r"नहीं|புரியல|\b(?:pata\s+nahi|don't\s+know|not\s+sure|no\s+idea)\b", r"पता\s+नहीं", r"தெரியல|தெரியாது")
CHARGE_WORRY = _any(r"\b(?:paise|charge)\s+" + gap(2) + r"kat(?:enge|ega|oge)", r"पैसे\s+" + gap(2) + r"कट(?:ेंगे|ेगा|ोगे)", r"காசு\s+" + gap(2) + r"(?:பிடிப்ப|கட்\s+ஆ)")

# "I don't want to talk to a machine" turns down the bot, not the conversation
NOT_A_BOT = _any(_BOT + r"\s+(?:se|से|கிட்ட|கூட|ட்ட)\s+" + gap(2) + r"(?:nahi|नहीं|नही|பேசி|பேச\s*(?:முடியாது|மாட்ட|வேண்டாம்|வேணாம்|பிடிக்கல))")
# "the house was locked" explains the failed attempt; it is not an address
HOUSE_SHUT = _any(r"\b(?:house|home|flat|gate|door)\s+(?:was|is|were|has\s+been)\s+(?:locked|closed|shut|empty)\b", r"\b(?:ghar|makan|makaan|flat)\s+(?:band|bandh|khali)\b|\btala\s+laga\b", r"(?:घर|मकान|फ्लैट)\s+(?:बंद|खाली)|ताला\s+(?:लगा|था)", r"வீடு\s+(?:பூட்டி|மூடி)")
# "morning is not possible, come in the evening": the slot that is ruled out is not the wish
_SLOT = r"(?:morning|afternoon|evening|subah|dopahar|shaam|सुबह|दोपहर|शाम|காலை\S*|மதியம்|மதியத்\S*|மாலை\S*|சாயந்தரம்|சாயந்திரம்|சாயங்காலம்)"
RULED_OUT = _any(_SLOT + r"\s+(?:(?:is|me|mein|ko|में|को|ல)\s+)?(?:not\s+(?:possible|good|ok|okay)|won't\s+work|doesn't\s+work|nahi(?!\s+(?:to\b|ho\s+sakta))|नहीं(?!\s+हो\s+सकता)|முடியாது|வேண்டாம்|வேணாம்|இல்ல)", r"\bnot\s+(?:in\s+the\s+)?(?:morning|afternoon|evening)\b", r"\bcan't\s+(?:do|make\s+it\s+in)\s+(?:the\s+)?(?:morning|afternoon|evening)s?\b")
DIRECTIONS = _any(r"\b(?:use|take|come\s+(?:to|from|via))\s+(?:the\s+)?(?:\w+\s+)?(?:gate|entrance|lane|door)\b|\b(?:wrong|old|other)\s+(?:gate|entrance|building|tower|block)\b", r"(?:அட்ரஸ்|முகவரி)", r"\bwali\s+gali\b|\bdarwaz[ae]\b", r"वाली\s+गली|दरवाज़?[ाे]|दरवाज[ाे]", r"(?:பச்சை|நீல|சிவப்பு|வெள்ளை)\s+(?:கேட்|கதவு|கலர்)")
NEW_HOME = _any(r"(?:फ़्लैट|फ्लैट|मकान|घर|गली)\s+(?:नंबर|नं)\s+" + gap(1) + r"(?:गलत|ग़लत)|\b(?:flat|house|door|street)\s+(?:number|no|num)\s+" + gap(1) + r"(?:wrong|galat|incorrect)\b", r"\bwe\s+(?:have\s+)?(?:shifted|moved)\b|\bi\s+(?:have\s+)?(?:shifted|moved)\b(?!\s+(?:on|my\s+money))|\bnew\s+(?:place|house|flat|home)\s+is\b", r"(?:வீடு|வீட்ட|ரூம்)\s+(?:மாத்தி|மாறி|மாறு)", r"(?:घर|मकान)\s+(?:बदल|शिफ्ट)\s*(?:लिया|दिया|गया|कर|हो)|\b(?:ghar|makaan|room)\s+(?:badal|shift|change)\s*(?:liya|diya|gaya|kar|ho)",
                r"\b(?:pin\s?code|address|pata)\s+" + gap(3) + r"(?:wrong|galat|incorrect|change|badal|sahi\s+kar|theek\s+kar|update)|\b(?:change|correct|update|fix)\s+" + gap(2) + r"(?:pin\s?code|address)\b", r"(?:एड्रेस|पता|पिन\s?कोड|पिनकोड)\s+" + gap(2) + r"(?:चेंज|बदल|गलत|ग़लत|सही\s+कर|ठीक\s+कर|अपडेट)|(?:பின்\s?கோடு|அட்ரஸ்|முகவரி|விலாசம்)\S*\s+" + gap(1) + r"(?:மாத்த|மாற்ற|தப்பு|தவறு|சரி\s+பண்ண)", r"\b(?:live\s+|share\s+|send\s+)?(?:my\s+)?location\s+(?:bhej|share|send|du|doon)|\b(?:send|share)\s+(?:you\s+)?(?:my\s+|the\s+)?location\b", r"\b(?:deliver|send|bring|come)\s+" + gap(3) + r"(?:to|at)\s+my\s+(?:office|shop|hostel|hotel|work\s?place|new\s+\w+)\b|\b(?:office|dukaan|hostel)\s+(?:pe|par|ki\s+jagah|me|mein)\s+" + gap(2) + r"(?:bhej|deliver|dena|de\s+d|ghar)", r"(?:ऑफिस|दुकान|घर|हॉस्टल)\s+की\s+जगह|(?:ऑफिस|दुकान|हॉस्टल)\s+(?:पर|में)\s+" + gap(1) + r"(?:भेज|दे\s+द)", r"(?:அலுவலக|ஆபீஸ்|ஆஃபீஸ்|கடை|ஹாஸ்டல்)\S*க்கு\s+" + gap(1) + r"(?:வரணும்|அனுப்ப|கொண்டு|குடு|மாத்த)", r"\b(?:moved|shifted)\s+(?:to|house|home)\b", r"\b(?:ghar|makaan)\s+(?:badal|shift)\b|\bshift\s+(?:ho|kar)\s+ga", r"(?:घर|मकान)\s+(?:बदल|शिफ्ट)|शिफ्ट\s+(?:हो|कर)\s+ग", r"(?:வீட்டுக்கு|வீடு)\s+மாறி")
BEFORE_LUNCH = _any(r"\bbefore\s+(?:lunch|noon|12)\b", r"\b(?:lunch|dopahar|12\s+baje)\s+se\s+pehle\b", r"(?:लंच|दोपहर|12\s+बजे)\s+से\s+पहले", r"(?:மதிய\S*|லஞ்ச்\S*)\s+" + gap(1) + r"முன்(?:னாடி|பு)")
NOT_THAT = _any(r"\b(?:don't|do\s+not)\s+do\s+(?:that|this|it)\b", r"\b(?:aisa|waisa|ye|yeh)\s+(?:mat|na)\s+kar", r"(?:ऐसा|वैसा|यह|ये)\s+(?:मत|न)\s+कर", r"வேண்டாம்[\s,.]+" + gap(2) + r"வர\s+(?:வேண்டாம்|வேணாம்)", r"(?:அப்படி|இப்படி|அத|அதை)\s+(?:பண்ணாத|செய்யாத|பண்ண\s+வேண்டாம்)")  # "no" to the proposal, whatever it was
HOUSE_NUMBER = _any(r"\b(?:door|flat|plot|ghar|makaan|makan)\s+(?:number|no|num)\b", r"(?:मकान|घर|फ्लैट|प्लॉट)\s+(?:नंबर|नम्बर)", r"(?:டோர்|கதவு|வீட்டு|பிளாட்)\s+(?:நம்பர|எண்)")


# "no hassle with change", "not the home address": the thing turned down is not the parcel
OTHER_THING_UNWANTED = _any(r"(?:இப்போதைக்கு|இப்ப|இப்போ)\s+வேண்டாம்", r"(?:காலை|மதிய|மாலை|சாயங்கால|நைட்|நாளை|இன்னைக்கு|அன்னைக்கு|அந்த\s+(?:நாள்|நேரம்|டைம்))\S*\s+வேண்டாம்|வேண்டாம்\s+(?:அந்த|இந்த)\s+(?:நாள்|நேரம்|டைம்)", r"\bmaybe\s+(?:i'll\s+|just\s+|later\s+)?(?:cancel|return)\b|\bshayad\s+(?:cancel|return|wapas)\b|शायद\s+(?:कैंसल|वापस|रद्द)|ஒருவேளை\s+(?:கேன்சல்|ரிட்டர்ன்)", r"\b(?:don't|do\s+not)\s+(?:want|like)\s+to\s+(?:deal\s+with|carry|handle|keep|arrange|search\s+for|look\s+for)\s+(?:\w+\s+)?(?:cash|change|coins|notes|money)\b", r"\b(?:i\s+)?was\s+(?:going|about)\s+to\s+(?:say\s+|ask\s+(?:you\s+)?to\s+)?(?:cancel|return)\s+(?:it|this)\b(?=\W+(?:but|then)\b)", r"\b(?:jhanjhat|jhanjat|tension|jhamela|hassle|pareshani)\s+(?:hi\s+)?nahi\s+(?:chahiye|leni|lena)\b|\b(?:don't|do\s+not)\s+(?:want|need)\s+(?:the|any|this|all\s+this)\s+(?:hassle|trouble|headache|tension|drama)\b",
                            r"(?:झंझट|टेंशन|परेशानी|झमेला)\s+(?:ही\s+)?नहीं\s+(?:चाहिए|लेनी|लेना)|(?:टेंशन|झंझट)\s+(?:வேண்டாம்|வேணாம்)", r"(?:address|முகவரி|அட்ரஸ்|தொல்லை|டென்ஷன்)\s+(?:வேண்டாம்|வேணாம்)|\b(?:ghar|home|purana|old)\s+(?:ka\s+|wala\s+)?(?:address|pata)\s+nahi\s+chahiye|(?:पता|एड्रेस)\s+नहीं\s+चाहिए")
# a bare insult word that describes the product: "reviews say it is useless, take it back"
PRODUCT_IS_BAD = re.compile(r"\b(?:useless|rubbish|bekaar|bekar|bakwas|pathetic|faltu)\b|बेकार|बकवास|மோசமான")
AT_THE_COMPANY = re.compile(r"\b(?:you|your|yours|company|service|tum|tumh\w*|aap|aapk\w*|log|delivery|courier|staff)\b|तुम|आप|लोग|कंपनी|सर्विस|நீங்க|உங்க|கம்பெனி|சர்வீஸ்")


def wants_person(t: str, declined: bool) -> bool:
    return bool(NOT_A_BOT.search(t)) or (not declined and bool(WANTS_PERSON.search(t)))


def refuses(t: str) -> bool:
    if CASH_ONLY.search(t):  # "leave it, I'll pay cash": the online payment is turned down, not the parcel
        return bool(NOT_TAKING.search(t))
    if ORDERED_BY_MISTAKE.search(t) and not _ABOUT_DETAILS.search(t):
        return True
    return bool(NOT_TAKING.search(t) or BOUGHT_ELSEWHERE.search(t) or TAKE_IT_AWAY.search(t))


_NO_CALLS_TA = re.compile(r"(?:கால்|ஃபோன்|போன்)\s+(?:பண்ணாத|செய்யாத|(?:பண்ண|செய்ய)\s+வேண்டாம்)[\u0B80-\u0BFF]*")


def ends_messages(t: str) -> bool:
    if _NUMBER_CHANGE.search(t):
        return False
    if END_MESSAGES.search(t) or LEAVE_ME.search(t):
        return True
    t = _NO_CALLS_TA.sub(" ", t)  # "don't call, message me": it is the calls that end, not the messages
    return any(_MESSAGE_WORD.search(c) and _END_WORD.search(c) and not _ABOUT_TIMING.search(c) for c in re.split(r"[.!?।\n]", t))


def rejects_online(t: str) -> bool:
    return bool(CASH_ONLY.search(t) or ONLINE_DOWN.search(t) or ONLINE_NOT.search(t))


def off_topic(t: str) -> bool:
    return bool(OTHER_BUSINESS.search(t) or GREETING_ONLY.search(t))


OPENS_WITH_YES = re.compile(r"^\W*(?:yes|yeah|ok|okay|sure|haan|haa|ha|ji|theek|thik)\b|^\W*(?:हाँ|हां|जी|ठीक)(?=[\s,])|^\W*(?:ஆமா|ஆமாம்|சரி|ஓகே)(?=[\s,])")
