"""Is this message a yes to exactly this proposal?

intent_patterns.explicit_consent accepts messages made of agreement words only. People often add a remark: "yep, I'll be
in", "yes cancel it, I don't need it", "sure, I'll pay right away". A remark is accepted only when it supports the very
action that was proposed; the rest must still be a clear yes. Everything else (conditions, doubts, questions, another
action) is asked again. The yes and its reasons are read clause by clause, see clauses.py.
A model never takes part in this decision.
"""
from __future__ import annotations

import re

from app.agents import clauses, intent_ideas as ideas, intent_patterns as ip
from app.agents.intent_patterns import NAHI, NAHI_HI, gap
from app.agents.spelling import standardise

_END = r"(?=\s*(?:[,.!;।]|$))"  # the remark ends the sentence: "I'll be in", not "I'll be in trouble"


def _remarks(*patterns: str) -> re.Pattern:
    return re.compile("|".join(f"(?:{p}){_END}" for p in patterns))


_THING_EN = r"(?:it|this|that|them|the\s+(?:parcel|order|package|item|thing))"
REMARKS = {
    "reattempt": _remarks(  # someone will be there
        r"(?:^|(?<=[.,!;]))\s*(?:will|gonna)\s+be\s+(?:at\s+)?(?:home|in|there|around|available)(?:\s+(?:then|that\s+day))?",
        r"\b(?:i'll|i\s+will|we'll|we\s+will)\s+(?:be\s+)?(?:wait(?:ing)?|(?:standing\s+|waiting\s+)?(?:at|near|by)\s+(?:the|my|our)\s+(?:main\s+)?(?:gate|door|reception|entrance|lobby|counter))(?:\s+(?:for\s+(?:it|you|him|them)|waiting|outside|then|downstairs|by\s+then))*",
        r"\b(?:i'll|i\s+will|we'll|we\s+will)\s+be\s+(?:in|home|there|back|free|at\s+home)\s+by\s+then", r"\b(?:main\s+|mai\s+|hum\s+)?(?:wait|intezaar|intezar)\s+(?:karunga|karungi|karenge|karta\s+hu|kar\s+raha\s+hu|kar\s+rahi\s+hu|kar\s+rahe\s+hain)",
        r"(?:मैं\s+|हम\s+)?इंत(?:ज़|ज|ज़)ार\s+(?:करूँगा|करूंगा|करूँगी|करूंगी|करेंगे|कर\s+रहा\s+हूँ|कर\s+रही\s+हूँ|रहेगा)", r"(?:मैं\s+|हम\s+)?(?:दरवाज़े|दरवाजे|गेट|नीचे)\s+(?:पर\s+|पे\s+)?(?:ही\s+)?(?:मिल\s+)?(?:मिलूँगा|मिलूंगा|मिलूँगी|मिलूंगी|मिलेंगे|जाऊँगा|जाऊंगा|जाऊँगी|जाऊंगी|रहूँगा|रहूंगा|रहूँगी|रहूंगी)",
        r"(?:நான்\s+|நாங்க\s+)?(?:காத்திருக்கேன்|காத்திருப்பேன்|காத்துட்டு\s+இருக்கேன்|காத்துட்டு\s+இருப்பேன்|வெயிட்\s+பண்றேன்|வெயிட்\s+பண்ணுறேன்|வாசல்ல\s+இருப்பேன்|கேட்ல\s+இருப்பேன்)",
        r"\b(?:i'll|i\s+will|we'll|we\s+will|someone\s+will|my\s+\w+\s+will)\s+be\s+(?:at\s+)?(?:in|home|there|around|available|free|waiting)(?:\s+(?:then|that\s+day|at\s+that\s+time|all\s+day))?",
        r"\b(?:i'm|i\s+am|we're|we\s+are)\s+(?:at\s+)?(?:home|free|available|around)(?:\s+(?:then|that\s+day|at\s+that\s+time|all\s+day))?",
        r"\bsee\s+(?:you|him|them|ya)\s+(?:then|there|that\s+day)", r"\b(?:lock|book|fix|schedule)\s+(?:it|that)(?:\s+in)?", r"\bthat\s+(?:day\s+and\s+(?:that\s+)?time|time|slot|day)(?:\s+(?:works|suits|is\s+(?:fine|good|ok|okay|perfect)))?(?:\s+(?:me|us|for\s+(?:me|us)))?",
        r"\b(?:us|usi)\s+(?:time|samay|din|waqt)\s+" + gap(3, "nahi|mat") + r"(?:hu|hoon|hun|hain|rahunga|rahungi|rahenge|milunga|milungi|milenge|aa\s+jaiye|aa\s+jao|aa\s+jana|bhej\s+do|bhej\s+dijiye)",
        r"\b(?:main|mai|hum|koi\s+na\s+koi)?\s*ghar\s+(?:pe|par|pr)\s+(?:hi\s+)?(?:hu|hoon|hun|hain|rahunga|rahungi|rahenge|milunga|milungi|milenge|hoga|rahega)", r"\bfix\s+kar\s+(?:do|dijiye)",
        r"(?:उस|उसी)\s+(?:समय|दिन|वक़्त|वक्त)\s+" + gap(3, "नहीं|मत") + r"(?:हूँ|हूं|हैं|रहूँगा|रहूंगा|रहूँगी|रहूंगी|रहेंगे|मिलूँगा|मिलूंगा|मिलेंगे|आ\s+जाइए|आ\s+जाओ|आ\s+जाना|भेज\s+दो|भेज\s+दीजिए)",
        r"(?:(?:मैं|हम|कोई\s+न\s+कोई)\s+)?घर\s+(?:पर|पे)\s+(?:ही\s+)?(?:हूँ|हूं|हैं|रहूँगा|रहूंगा|रहूँगी|रहूंगी|रहेंगे|मिलूँगा|मिलूंगा|मिलूँगी|मिलूंगी|मिलेंगे|होगा|रहेगा)",
        r"(?:(?:நான்|நாங்க|நாங்கள்|யாராவது)\s+)?(?:அந்த\s+நேரம்\s+|அப்போ\s+|அன்னைக்கு\s+)?வீட்(?:டுல|டில்|ல|லேயே|டுலயே)\s*(?:தான்\s+)?(?:இருப்பேன்|இருப்போம்|இருக்கேன்|இருக்கோம்|இருப்பாங்க)",
        r"(?:அந்த|அதே)\s+(?:நேரம்|டைம்|நாள்)(?:\s+(?:ஓகே|சரி|வசதி))?(?:\s+தான்)?", r"(?:அதே\s+நேரத்துக்கு|அப்பவே|அப்போவே)\s+(?:வாங்க|வரலாம்|கொண்டு\s+வாங்க)",
    ),
    "rto": _remarks(  # why it goes back
        r"வேண்டாம்(?=\s*,\s*(?:திருப்பி|ரிட்டர்ன்|கேன்சல்|ரத்து))",
        r"\b(?:i\s+|we\s+)?(?:really\s+|just\s+)?(?:don't|do\s+not|no\s+longer|didn't)\s+(?:really\s+)?(?:want|need|require)\s+" + _THING_EN + r"(?:\s+(?:any\s?more|now))?",
        r"\b(?:mujhe\s+|humein\s+|hume\s+)?(?:nahi\s+rakhna|rakhna\s+nahi)(?:\s+(?:hai|mujhe|humein|hume|ab))*", r"(?:मुझे\s+|हमें\s+)?(?:नहीं\s+रखना|रखना\s+नहीं)(?:\s+(?:है|मुझे|हमें|अब))*",
        r"\b(?:i\s+have\s+|i've\s+|have\s+)?no\s+(?:use|need)\s+(?:for|of)\s+" + _THING_EN + r"(?:\s+(?:any\s?more|now))?", r"\b(?:i've|i\s+have|we've|i)\s+changed\s+my\s+mind(?:\s+about\s+(?:it|this|the\s+\w+))?",
        r"\bi\s+(?:never|didn't)\s+order(?:ed)?\s+(?:it|this|that)", r"\b(?:it's|it\s+is|this\s+is)\s+(?:no\s+use|useless|of\s+no\s+use)(?:\s+(?:to\s+me|now))?",
        r"\b(?:ab\s+|mujhe\s+|iska\s+|iski\s+|mere\s+)*(?:koi\s+)?(?:use|kaam|kaam\s+ka|kaam\s+ki|zarurat|fayda)\s+(?:hi\s+)?(?:ab\s+)?" + NAHI + r"(?:\s+(?:hai|rahi|raha))?",
        r"\b(?:mujhe\s+|humein\s+|ab\s+|ye\s+|yeh\s+)*(?:nahi\s+chahiye|chahiye\s+(?:hi\s+)?nahi)(?:\s+(?:hai|ye|yeh|ab|mujhe))?", r"\b(?:mujhe\s+|mera\s+)?(?:wapas|return|cancel)\s+hi\s+(?:karna|karwana|bhejna)\s+(?:tha|hai|chahta\s+tha)", r"\b(?:mood|mann?|iraada)\s+badal\s+(?:gaya|gya)(?:\s+hai)?",
        r"(?:अब\s+|मुझे\s+|मेरे\s+|इसका\s+|इसकी\s+|ये\s+|यह\s+)*(?:कोई\s+)?(?:काम\s+का|काम\s+की|काम|ज़रूरत|जरूरत|फायदा|फ़ायदा)\s+(?:ही\s+)?" + NAHI_HI + r"(?:\s+(?:है|रही|रहा))?",
        r"(?:मुझे\s+|हमें\s+|अब\s+|ये\s+|यह\s+)*(?:नहीं\s+चाहिए|चाहिए\s+(?:ही\s+)?नहीं)(?:\s+(?:ये|यह|अब|मुझे))?", r"(?:मुझे\s+)?(?:वापस|रिटर्न|कैंसल)\s+ही\s+(?:करना|करवाना|भेजना)\s+(?:था|है)", r"(?:मेरा\s+)?(?:मन|इरादा)\s+बदल\s+गया(?:\s+है)?",
        r"(?:எனக்கு\s+|எங்களுக்கு\s+|இனி\s+|இனிமே\s+|அது\s+|இது\s+)*(?:தேவை\s*(?:யில்லை|யில்ல|இல்லை|இல்ல)|தேவைப்படாது)(?:\s+(?:இது|அது|எனக்கு))?",
        r"(?:எனக்கு\s+|எங்களுக்கு\s+|இனி\s+|இனிமே\s+|அது\s+|இது\s+)+வேண்டாம்(?:\s+(?:இது|அது|எனக்கு))?", r"வேண்டாம்\s+(?:இது|அது|எனக்கு)",  # not the bare word: "cancel? no"
    ),
    "prepaid": _remarks(  # how it will be paid
        r"\b(?:i'd|i\s+would)\s+rather\s+pay\s+(?:online|by\s+upi|via\s+upi)(?:\s+than\s+(?:wait\s+for\s+|arrange\s+|look\s+for\s+|find\s+)?cash)?", r"\b(?:main\s+)?(?:online|upi)\s+(?:se\s+)?(?:hi\s+)?(?:pay\s+|payment\s+)?kar(?:unga|ungi|enge|\s+(?:dete|lete)(?:\s+(?:hain|hai|hu))?)",
        r"(?:हम\s+|मैं\s+)?ऑनलाइन\s+(?:ही\s+)?(?:पेमेंट\s+|पे\s+)?कर\s+(?:देते|लेते|देता|देती|लेता|लेती)\s+(?:हैं|हूँ|हूं)", r"(?:நான்\s+)?ஆன்லைன்\S*\s+(?:பேமெண்ட்\s+|பே\s+)?(?:பண்ணிக்கிறேன்|பண்ணிடறேன்|பண்ணிடுறேன்|பண்றேன்|கட்டிக்கிறேன்)",
        r"\b(?:main\s+|mai\s+)?(?:pay|payment)\s+kar\s+(?:deta|deti|dunga|dungi|denge|dete)(?:\s+(?:hu|hoon|hun|hain))?",
        r"\b(?:i'll|i\s+will|i\s+can|we'll|will)\s+(?:pay|do\s+it|clear\s+it|settle\s+it|transfer(?:\s+it)?)(?:\s+(?:online|by\s+upi|via\s+upi|from\s+my\s+phone|right\s+away|now|today|immediately|at\s+once|there|then|with\s+it|through\s+it))*",
        r"\b(?:i'll|i\s+will)\s+pay\s+(?:as\s+soon\s+as|once|when)\s+(?:it|the\s+link|i)\s+(?:lands|comes|arrives|gets\s+here|get\s+it|have\s+it|is\s+here)",
        r"\b(?:upi|online|gpay|google\s+pay|phonepe|paytm|card|that|this)\s+(?:is|works|would\s+be|will\s+be)\s+(?:much\s+|way\s+|far\s+)?(?:easier|better|simpler|best|easy|convenient|fine|good)(?:\s+(?:for\s+(?:me|us)|anyway|anyways|too|also))*",
        r"\b(?:main\s+|mai\s+)?(?:abhi\s+|turant\s+)?(?:gpay|google\s+pay|phonepe|paytm|upi|online|phone|mobile|card)\s+(?:se\s+|pe\s+)?(?:hi\s+)?(?:abhi\s+|turant\s+)?(?:kar|de|bhej|pay\s+kar|bhar)\s*(?:dunga|dungi|denge|deta|deti|dun|du)(?:\s+(?:hu|hoon|hun|hain))?",
        r"\b(?:main\s+|mai\s+)?(?:abhi|turant)\s+(?:pay\s+)?(?:kar|de|bhar)\s*(?:dunga|dungi|denge|deta|deti)(?:\s+(?:hu|hoon|hun|hain))?", r"\bonline\s+hi\s+(?:sahi|theek|thik|better|accha|acha)(?:\s+(?:hai|rahega))?", r"\b(?:cash\s+ka\s+jhanjhat|cash\s+ki\s+tension)\s+(?:khatam|nahi)",
        r"(?:मैं\s+)?(?:अभी\s+|तुरंत\s+|फ़ौरन\s+)?(?:(?:यूपीआई|ऑनलाइन|मोबाइल|फोन|गूगल\s+पे|जीपे|फोनपे|पेटीएम|कार्ड)\s+(?:से\s+)?)?(?:ही\s+)?(?:अभी\s+|तुरंत\s+)?(?:पे\s+)?(?:भर|कर|दे)\s+(?:दूँगा|दूंगा|दूँगी|दूंगी|देंगे|देता\s+हूँ|देता\s+हूं|देती\s+हूँ|देती\s+हूं)", r"ऑनलाइन\s+ही\s+(?:ठीक|सही|अच्छा|बेहतर)(?:\s+(?:है|रहेगा))?",
        r"(?:நான்\s+)?(?:இப்பவே\s+|உடனே\s+)?(?:(?:ஆன்லைன்\S*|யுபிஐ\S*|ஜிபே\S*|போன்ல|மொபைல்ல)\s+)?(?:இப்பவே\s+|உடனே\s+)?(?:கட்டறேன்|கட்டுறேன்|கட்டிடறேன்|கட்டிடுறேன்|அனுப்பறேன்|அனுப்புறேன்|பே\s+பண்றேன்|பண்ணிடறேன்|பண்றேன்)", r"ஆன்லைன்\S*\s+(?:தான்\s+)?(?:வசதி|ஈஸி|நல்லது|பெஸ்ட்)",
    ),
    "address_update": _remarks(r"\b(?:that|this|it)(?:'s|\s+is)\s+(?:the\s+)?(?:right|correct|my)\s+(?:address|one|place)", r"\b(?:yahi|yehi)\s+(?:sahi\s+)?(?:address|pata)\s+(?:sahi\s+)?hai", r"(?:यही|यह)\s+(?:सही\s+)?(?:पता|एड्रेस)\s+(?:सही\s+)?है"),
}
_CLEAR_YES = re.compile(
    r"^\W*(?:yea|go\s+for\s+it)\b|^\W*हव(?=[\s,.!।]|$)|"
    r"^\W*(?:that's\s+right|chalo\s+(?:theek|thik)|(?:hmm+|ah+|um+)\s*,?\s+(?=(?:yes|ok|okay|haan|ha|theek|thik|aa\s+jao|bhej)\b))|^\W*(?:ह?म्+म*|हम्म)\s*,?\s+(?=(?:हाँ|हां|जी|ठीक))|^\W*(?:ஹ்?ம்+(?:ம்)*|ம்ம்)\s*,?\s+(?=(?:சரி|ஆமா|ஓகே|அனுப்பு|வாங்க))|"
    r"^\W*(?:k\s+(?=done|ok|yes))?(?:(?:oh|arey|are|arre|accha|acha|अरे|अच्छा|ம்ம்)\s*,?\s+)?(?:yes|yeah|yep|yup|ya|ok|okay|okk|sure|correct|confirm|confirmed|perfect|great|fine|alright|agreed|absolutely|definitely|certainly|of\s+course|exactly|please\s+do|works\s+for\s+(?:me|us)|(?:good|accha|acha|badhiya)\s+idea|online\s+hi\s+(?:theek|thik|sahi)|go\s+ahead|do\s+it|"
    r"sounds\s+good|looks\s+good|(?:that|this)\s+(?:works|suits|would\s+be\s+(?:best|great|good|perfect))|(?:100|hundred)\s*(?:percent|%)|why\s+not|i\s+(?:agree|confirm)|no\s+(?:problem|issue|objection)s?\s*,?\s+(?=\w)|"
    r"haan|haa|han|ji|haanji|hanji|theek|thik|sahi|bilkul|chalega|manzoor|zaroor|pakka|done|set\s+hai|sahmat)\b"
    r"|^\W*👍|^\W*(?:यही\s+चाहिए\s+था|जैसा\s+(?:आपने|आप)\s+(?:कहा|कहें|कह\s+रहे)|अच्छा\s+(?:विचार|आइडिया)|अच्छा\s*,?\s+(?=(?:बदल|कर|भेज)\s+(?:दो|दें|दीजिए))|हूँ(?=\s*,)|चलेगा|ऑनलाइन\s+ही\s+(?:ठीक|सही)|हाँ|हां|हओ|जी|ठीक|बिल्कुल|बिलकुल|ओके|सही|ज़रूर|जरूर|अवश्य|मंजूर|मंज़ूर|पक्का|सहमत|(?:मुझे\s+)?कोई\s+(?:आपत्ति|दिक्कत|परेशानी|ऐतराज़|ऐतराज)\s+नहीं)(?=[\s,.!।]|$)"
    r"|^\W*(?:ம்ம்\s+)?(?:ஆம்|ஆமாம்|ஆமா|ஆமாங்க|சரி|சரிங்க|ஓகே|ஓகேங்க|கண்டிப்பா|கண்டிப்பாக|நிச்சயமா|நிச்சயமாக|தாராளமா|உறுதி|(?:எனக்கு\s+)?சம்மதம்|நல்ல\s+(?:யோசனை|ஐடியா)|மாத்தி(?:க்கோங்க|டுங்க)|அதான்\s+நல்லது|அதுதான்\s+நல்லது|பரவால்ல|(?:அப்படியே\s+)?பண்ணிடுங்க|ம்\s+சரி)(?=[\s,.!]|$)"
    r"|^\W*(?:ji\s+)?(?:sahi|theek|bilkul\s+sahi)\s+samjhe(?:\s+aap)?\b|^\W*that\s+suits\s+me\b|^\W*(?:ye+s+\b|(?:अच्छा)\s*,?\s+(?=(?:बदल|कर|भेज)\s+(?:दो|दें|दीजिए))|(?:accha|acha|hmm\s+(?:theek|thik|ok))\s*,?\s+(?=(?:badal|le\s+jao|kar\s+do|wapas|cancel|return|bhej|link)))|^\W*அந்த\s+நேரம்\s+(?:எனக்கு\s+)?வசதி\s+தான்")
# What may stand next to the yes, beyond intent_patterns' agreement words. Only read after a clear yes.
_FILLER = re.compile(
    r"\b(?:best|badhiya|accha|acha|sahi|theek|perfect)\s+rahega\b|(?:बढ़िया|अच्छा|सही|ठीक|बेस्ट)\s+रहेगा|"
    r"(?<!\S)हव(?=[\s,.!।]|$)|"
    r"\b(?:hmm+|ah+|um+)\s*,?\s+(?=(?:yes|ok|okay|haan|ha|theek|thik|aa\s+jao|bhej)\b)|हम्म\s*,?\s+(?=(?:हाँ|हां|जी|ठीक))|(?:ஹ்ம்ம்|ம்ம்|ஹ்ம்)\s*,?\s+(?=(?:சரி|ஆமா|ஓகே|அனுப்பு|வாங்க))|"
    r"\b(?:i\s+mean(?=\s+(?:yes|haan|ok))|(?:oh|arey|arre|are)\b(?=\s*,?\s+(?:yes|ok|haan))|would\s+be|best|100\s*percent|hundred\s*percent|percent|why\s+not|i\s+confirm|confirm\s+from\s+my\s+side|from\s+my\s+side|objections?|set\s+hai|sahmat|over|along|across|it\s+over|then|right\s+away|day\s+and\s+time|badal|wapsi|for\s+me|kariye|kar\s+dena|krna|100)\b|100\s*%"
    r"|\b(?:(?:good|accha|acha|badhiya)\s+idea|bhejiye|to\s+me)\b|👍|यही\s+चाहिए\s+था(?:\s+मुझे)?|जैसा\s+(?:आपने|आप)\s+(?:कहा|कहें|कह\s+रहे)(?:\s+(?:हैं|हो))?(?:\s+वैसा(?:\s+ही)?)?|विचार|आइडिया|நல்ல\s+(?:யோசனை|ஐடியா)"
    r"|हओ|बिलकुल|सहमत|हूँ|हूं|बदल|वापसी|लौटा|(?:मुझे\s+)?कोई\s+(?:आपत्ति|दिक्कत|परेशानी|ऐतराज़|ऐतराज)\s+नहीं(?:\s+है)?|आइए|आइएगा|ले(?=\s+(?:आ|जा))|जा(?:इए|ओ)"
    r"|आओ(?=\s|[,.!।]|$)|\bye+s+\b|\bhmm(?=\s+(?:theek|thik|ok)\b)|\b(?:yahin|yahi|yahan)\s+(?=daal|bhej)|\bdaal(?=\s+(?:do|dijiye|dena)\b)|ले\s+(?:आओ|आना)|\bk(?=\s+(?:done|ok|yes)\b)|\bgo\s+for\s+it\b|\b(?:sahi|theek)\s+samjhe(?:\s+aap)?\b|\bthat\s+suits\s+me\b|\blauta\b|\byaar\b|(?<!\S)(?:यार|अच्छा)(?=\s|,|$)|यही\s+अच्छा\s+रहेगा|(?<!\S)ம்(?=\s)|(?:அப்படியே\s+)?(?:பண்ணிடுங்க|பண்ணுங்க)|உறுதி\s+செய்யுங்கள்|அந்த\s+நேரம்\s+(?:எனக்கு\s+)?வசதி\s+தான்"
    r"|ம்ம்|தாராளமா|உறுதி\s+(?:பண்றேன்|செய்கிறேன்)|உறுதி|சம்மதம்|அதான்|அதுதான்|பரவால்ல|மாத்திக்கோங்க|மாத்துங்க|மாத்திடுங்க|போடுங்க|போட்டுடுங்க|போட்ருங்க|எடுத்துட்டு\s+போங்க|எடுத்துக்கோங்க")


# The ordinary words for each action: "yes, bring it", "ok, make it prepaid". Read only after a clear yes, and only for the
# action that was proposed; what is left must still be agreement.
_TAMIL = r"(?<![\u0B80-\u0BFF])"
ACTION = {
    "reattempt": re.compile(r"\b(?:deal|(?:do|make|attempt)\s+(?:the|this|that)\s+delivery|as\s+(?:proposed|planned|discussed|agreed|suggested|you\s+(?:said|suggested|proposed))|(?:at\s+)?(?:the\s+)?same\s+(?:time|slot|day)(?:\s+(?:pe|par|pr|me|mein|ko))?|at\s+that\s+(?:time|hour)|over\s+here|rakh(?=\s+(?:do|dijiye|lo|dena))|(?:wahi|usi)\s+(?:time|slot|din|samay)\s+(?:pe|par|pr|me|mein|ko))\b|(?<!\S)वही(?=\s+(?:डिलीवरी|डिलिवरी))|(?:वही|उसी)\s+(?:दिन|टाइम|समय|स्लॉट)|(?<!\S)रख(?=\s+(?:दो|दें|दीजिए|लो|देना))|அந்த\s+நேரத்துக்கே|\b(?:deliver(?:\s+(?:it|the\s+\w+))?|delivery|come(?:\s+on)?|bring|drop(?:\s+it)?(?:\s+off)?|(?:aa|de|le\s+aa|dekar)\s+(?:jaiye|jaiyega|jaana|jana|dena|do)|aaiye|aaiyega|laiye|le\s+(?:aaiye|aao|aana|aaiyega)|wahi|usi|that|time|slot|samay|din)\b"
                            r"|डिलीवरी|डिलीवर|पार्सल|सामान|(?<!\S)(?:दे|ले)\s+(?:जाइए|जाओ|जाना|जाइएगा|आइए|आओ|आना)|(?<!\S)(?:वही|उसी|स्लॉट)(?!\S)|" + _TAMIL + r"(?:டெலிவரி|பார்சல\S*|வந்துடுங்க|வந்துருங்க|வந்திடுங்க|வரலாம்|குடுத்துடுங்க|கொடுத்துடுங்க|குடுங்க|கொடுங்க|(?:அந்த|அதே)\s+(?:டைம்|நேரம்|நாள்)\S*)"),
    "rto": re.compile(r"\b(?:hi(?=\s+bhej)|(?:return|cancel|cancellation)\s+(?:ka\s+|ki\s+)?(?:process|request|pickup)(?:\s+(?:shuru|start|initiate|chalu))?|(?:start|begin|initiate)\s+the\s+(?:return|cancellation)(?:\s+process)?|(?:wapas|return)\s+(?:hi\s+)?bhejna\s+hai|dono|both|off|to\s+them)\b|वापसी\s+(?:का|की)(?:\s+ही)?|(?<!\S)दोनों(?!\S)|(?:செய்து|போகட்டும்|ப்ராசஸ்|ஆரம்பிங்க)|\b(?:karke|karkar|jaiye|jaiyega|parcel|order|item|product|saman|samaan|to\s+the\s+(?:seller|shop|company)|seller|lauta|dilwa)\b|(?<!\S)(?:पार्सल|ऑर्डर|आर्डर|सामान|करके|लौटा|ले\s+जाइए|ले\s+जाओ)(?=[\s,.!।]|$)|" + _TAMIL + r"(?:ஆர்டர\S*|பார்சல\S*|பண்ணி|பண்ணிட்டு|எடுத்துட்டு\s+போங்க|எடுத்துக்கோங்க)"),
    "prepaid": re.compile(r"\b(?:abhi(?=\s+(?:bhej|de|share|link))|(?:change|convert|switch|move)\s+(?:it|this|the\s+order|my\s+order)\s+to\s+(?:a\s+|an\s+)?(?:upi|online|payment|prepaid)(?:\s+(?:link|payment))?|(?:the|a|that|your)\s+(?:upi\s+|payment\s+)?link|(?:payment|pay|upi)\s+(?:ka|ki|wala|wali)\s+link|order\s+(?:ko\s+)?online\s+(?:pe|par|me|mein)\s+(?:daal|kar)|online\s+(?:pe|par|me|mein))\b|(?:पेमेंट|भुगतान|यूपीआई)\s+(?:का|वाला|वाली)\s+लिंक|ஆன்லைனே|(?:அப்படியே\s+)?மாத்தி(?=\s+(?:லிங்க்|குடு|கொடு|விடு))|\b(?:payment|prepaid|make\s+it(?=\s+(?:online|prepaid|upi))|(?:change|convert|switch|move)\s+(?:it\s+)?to(?=\s+(?:online|prepaid|upi))|i\s+(?:want|prefer|would\s+like)\s+to\s+pay(?=\s+(?:online|by|via|with))|pay(?=\s+(?:online|by\s+upi|via\s+upi))|via|with|by)\b"
                          r"|(?<!\S)अभी(?=\s+(?:भेज|दे|शेयर|लिंक))|(?<!\S)(?:पेमेंट|शेयर|पे|दे(?=\s+(?:दो|दें|दीजिए|दीजिएगा)))(?=[\s,.!।]|$)|" + _TAMIL + r"(?:பேமெண்ட்\S*|பேமென்ட்\S*|ஆன்லைன்\S*|குடுங்க|கொடுங்க|ஷேர்|மாத்துங்க|மாத்திடுங்க)"),
}
_INSTRUCTS = {"rto": re.compile(
    r"^\W*(?:please\s+|pls\s+|kindly\s+)?(?:return|send)\s+(?:it|this|that|the\s+(?:parcel|order|package|item))\s+(?:back\s+)?to\s+the\s+(?:seller|shop|company)\b"
    r"|^\W*(?:please\s+)?(?:ise\s+|isko\s+|parcel\s+|order\s+)?seller\s+ko\s+(?:wapas|return)\s+(?:kar|bhej)\s*(?:do|dijiye|dijiyega|den)\b"
    r"|^\W*(?:कृपया\s+)?(?:इसे\s+|इसको\s+|पार्सल\s+|ऑर्डर\s+)?(?:विक्रेता|सेलर|दुकानदार)\s+को\s+(?:वापस|रिटर्न|लौटा)\s+(?:(?:कर|भेज)\s+)?(?:दो|दें|दीजिए|दीजिएगा)(?=[\s,.!।]|$)"
    r"|^\W*(?:தயவுசெய்து\s+)?(?:இதை\s+|பார்சல\S*\s+)?(?:விற்பனையாளருக்கு|செல்லருக்கு|கடைக்கு|கடைக்கே)\s+திருப்பி\s+(?:அனுப்புங்க|அனுப்பிடுங்க|அனுப்புங்கள்|அனுப்பி\s+விடுங்க)(?![\u0B80-\u0BFF])")}
_ALONE = re.compile(r"^\W*(?:done|why\s+not|now|हूँ|अच्छा|ம்ம்)\W*$")  # too vague without anything else


def _yes(t: str) -> bool:
    from app.agents.nlu_rules import YES, _has
    return _has(t, YES) or ip.agrees(t)


# "confirmd", "cofirmed": one slip in a word this long cannot be another word. Short ones ("k", "confrm") stay unclear.
_CONFIRMED = re.compile(r"\b(?:confirmd|confrmed|cofirmed|confimed|confired|conirmed|cnfirmed|confirmed+|confiremd|confrimed|comfirmed)\b")


def _mend(t: str) -> str:
    return _CONFIRMED.sub("confirmed", t)


def confirms(text: str, proposal: str) -> bool:
    """True only for a clear yes to this proposal, alone or with remarks that support it."""
    t = _mend(standardise(text.lower().replace("’", "'")))
    if proposal == "rto" and _BARE_NO_NEED.search(t):
        return False
    if proposal == "prepaid":
        t = clauses.without_payment_on_arrival(t)
    return _confirms(t, proposal) or (not clauses.rejects(clauses.without_reasons(t, proposal), proposal) and not ip.refuses_consent(t) and ip.consents(clauses.without_reasons(t, proposal))
                                      and clauses.agrees_then_explains(t, proposal, lambda c: _confirms(c, proposal), lambda c: _wishes(c, proposal)))


_ASKS = re.compile(r"[?？]|\b(?:kya|kyun?|kab|kitna|kitne|kaise)(?:\W*$|\s*,)|என்ன\s+(?:ஆகும்|ஆவும்)|\bwhat\s+(?:happens|if)\b|\bkya\s+hoga\b|क्या\s+होगा|(?:क्या|क्यों|कब|कितना|कैसे)(?:\W*$|\s*,)")
NAMES_LINK = clauses.NAMES["prepaid"]
_WHEN = re.compile(r"\b(?:when|kab)\b|(?<!\S)कब|எப்ப")
# "ok, no need": does it turn down the parcel or the return? "I don't want it" is clear, the bare word is not.
_BARE_NO_NEED = re.compile(r"^\W*[^\s,.!]+\s*[,.!]?\s+(?:வேண்டாம்|வேணாம்|no\s+need|not\s+needed|zarurat\s+nahi|ज़रूरत\s+नहीं|जरूरत\s+नहीं)\W*$")
_NEEDS = re.compile(r"\b(?:i|we)\s+(?:really\s+|still\s+)?(?:need|want)\b|\bchahiye\b(?!\s+nahi)(?<!nahi chahiye)|(?<!नहीं )चाहिए(?!\s+नहीं)|வேணும்|வேண்டும்")
_TELL_FIRST = re.compile(r"\b(?:how\s+much|tell\s+me|let\s+me\s+know|pehle\s+" + gap(4) + r"bata\w*|kitna|kitne)\b|पहले\s+" + gap(4) + r"बता|कितन|முன்னாடி|எவ்ளோ|எவ்வளவு|சொல்லுங்க")
_NOT_ANY_MORE = re.compile(r"(?:बोला|कहा|bola|kaha)\s+(?:था|tha|thi).*(?:बदल|badal)|\b(?:said|did\s+say)\s+(?:yes|ok)\b.*\bbut\b|(?:said|had\s+agreed).*\bchanged\s+my\s+mind\b|(?:சொன்னேன்).*(?:மாறி|மாத்தி)")
_SELLER_FIRST = re.compile(r"\b(?:first|pehle)\s+" + gap(5) + r"(?:talk|speak|call|baat)\b|पहले\s+" + gap(5) + r"(?:बात|कॉल)(?=\s)|(?:முதல்ல|முன்னாடி)\s+" + gap(5) + r"(?:பேச|கால்)")
_NO_MONEY = re.compile(r"\b(?:don't|do\s+not)\s+have\s+(?:any\s+|the\s+|enough\s+)?money\b|\bno\s+money\b|\b(?:paise|paisa)\s+(?:hi\s+)?nahi\s+(?:hai|hain|h)\b|पैसे\s+(?:ही\s+)?नहीं\s+(?:हैं|है)|பணம்\s+" + gap(1) + r"(?:இல்ல|இல்லை|இல்லைங்க|இல்லீங்க)(?=[\s,.!]|$)")
_TELLS_LATER = re.compile(r"\b(?:tak|by|until|after)\b.*\bbata\w*|\bkal\s+" + gap(3) + r"bata\w*|कल\s+" + gap(3) + r"बता|\b(?:i'll|i\s+will)\s+" + gap(2) + r"(?:tell|inform|let\s+you\s+know|confirm)\b|நாளைக்கு\s+" + gap(3) + r"சொல்")
_STARTS_WITH_NO = re.compile(r"^\W*(?:no|nahi)\s+(?!problem|issue|objection|worr|need|cash|money|idea|one|clue|paise|pata)\w|^\W*नहीं\s+(?!पता|मालूम|मिल|आया|पैसे)\S|^\W*(?:இல்ல|வேண்டாம்)\s+\S")
_EITHER = re.compile(r"\bya\s+(?:mat|na|nahi)\b|\bor\s+(?:don't|not)\b|या\s+(?:मत|न|नहीं)(?=\s|$)")
_CONDITION = re.compile(r"\b(?:if|unless|provided)\b|\bagar\b|(?<!\S)अगर(?=\s)|\S(?:லேன்னா|லன்னா|ட்டா|ந்தா|ய்தா|ஞ்சா)(?=\s)")


def _wishes(explanation: str, proposal: str) -> bool:
    """The words after the yes ask for something themselves: a day, a discount, a person, an end to messages, ..."""
    from app.agents.nlu_rules import classify
    u = classify(explanation)
    return bool(u.date or u.slot or u.night_requested) or u.intent not in ("unclear", "yes", FITTING.get(proposal))


FITTING = {"rto": "refuse", "prepaid": "prepaid", "reattempt": "reattempt"}  # the intent that repeats the proposal


# A day or a time of day, with the small words that belong to it: "kal wale slot me", "शाम को ही", "on friday"
_NAMED_DAY = re.compile(
    r"\b(?:(?:on|for|this|coming)\s+)?(?:the\s+)?(?:day\s+after\s+tomorrow|tomorrow|today|(?:mon|tues|wednes|thurs|fri|satur)day)\b(?:\s+(?:itself|only))?"
    r"|\b(?:kal|parso|aaj|somvar|mangalvar|mangalwar|budhvar|budhwar|guruvar|guruwar|shukravar|shukrawar|shanivar|shaniwar)\b(?:\s+(?:ko|ke|ka|hi|wale|wala|wali)\b)*"
    r"|(?<!\S)(?:कल|परसों|परसो|आज|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार)(?:\s+(?:को|के|का|ही|वाले|वाला|वाली)(?=[\s,.!।]|$))*(?=[\s,.!।]|$)"
    r"|(?<![\u0B80-\u0BFF])(?:நாளை\s*மறுநாள்|நாளை|இன்னைக்கு|இன்று|திங்கள்|செவ்வாய்|புதன்|வியாழன்|வெள்ளி|சனி)(?:க்கிழமை)?(?:க்கு|க்கே|க்குத்|யே)?(?:\s+தான்)?(?![\u0B80-\u0BFF])")
_NAMED_SLOT = re.compile(
    r"\b(?:(?:in\s+the|for\s+the|the|this)\s+)?(?:morning|afternoon|evening)\b(?:\s+(?:slot|time|itself|only|wala|wale|wali|ko|me|mein|hi)\b)*"
    r"|\b(?:subah|shaam|sham|dopahar)\b(?:\s+(?:ko|ke|ka|hi|me|mein|wale|wala|wali|slot|time)\b)*"
    r"|(?<!\S)(?:सुबह|शाम|दोपहर)(?:\s+(?:को|के|का|में|ही|वाले|वाला|वाली|समय|टाइम|स्लॉट)(?=[\s,.!।]|$))*(?=[\s,.!।]|$)"
    r"|(?<![\u0B80-\u0BFF])(?:காலை|மதியம்|மதியத்து|மாலை|சாயங்காலம்|சாயந்தரம்|சாயந்திரம்)(?:ல|யில|யிலேயே|க்கு|மே)?(?:\s+(?:தான்|டைம்|நேரம்))?(?![\u0B80-\u0BFF])")


def without_named_slot(t: str, proposed: dict, today) -> str | None:
    """"yes, tomorrow evening": the message without its day and time, if they are exactly the proposed ones. None if any
    of them is another one; the caller then treats the message as a wish for that other slot."""
    from app.agents.nlu_rules import parse_day, parse_slot
    days, slots = [m.group() for m in _NAMED_DAY.finditer(t)], [m.group() for m in _NAMED_SLOT.finditer(t)]
    if not days and not slots:
        return None
    if any(str(parse_day(d, today)[0]) != proposed.get("date") for d in days) or any(parse_slot(s)[0] != proposed.get("slot") for s in slots):
        return None
    return _NAMED_SLOT.sub(" ", _NAMED_DAY.sub(" ", t))


def answer(text: str, u, proposal: str, proposed: dict | None = None, today=None) -> str:
    """What the message says to the proposal: "consent", or the intent to act on. `u` is the context-free reading,
    `proposed` the pending write, so that a yes may repeat its day and time."""
    t = _mend(standardise(text.lower().replace("’", "'")))
    timed = bool(u.date or u.slot or u.night_requested)
    intent = u.intent
    if timed and proposal == "prepaid" and not _wishes(clauses.without_reasons(t, proposal), proposal):
        timed = False  # "I'll pay after lunch" is no time for a visit
        intent = "prepaid" if intent == "reattempt" else intent
    if timed and proposal == "reattempt" and proposed and u.intent in ("yes", "unclear", "reattempt", "keep_order") and not u.night_requested:
        from app.agents.dates import today_ist
        rest = without_named_slot(t, proposed, today or today_ist())
        if rest is not None and confirms(rest, proposal):
            return "consent"
    if timed and proposal == "prepaid" and intent == "reattempt" and ideas.OPENS_WITH_YES.search(t) and not ip.brings(t):
        return "unclear"  # "yes, send it, but the day after, not today": the link or the parcel?
    fits = {"yes", "unclear", FITTING.get(proposal, "yes")} | ({"no_cash"} if proposal == "prepaid" else {"keep_order", "address"} if proposal == "reattempt" else set())
    if intent in fits and not timed and confirms(text, proposal):
        return "consent"
    if proposal == "rto" and u.intent in ("refuse", "unclear", "yes", "no") and _SELLER_FIRST.search(t):
        return "human"  # "send it back, but first let me talk to the seller"
    if proposal == "prepaid" and (u.intent in ("no_cash", "unclear", "no") or (u.intent == "reattempt" and not timed)) and _NO_MONEY.search(t):
        return "no_cash"  # no money at all, not only no notes: no link, an offer for another day
    if timed and u.intent == "reattempt" and proposal != "reattempt" and _TELLS_LATER.search(t):
        return "unclear"  # "I'll tell you by tomorrow" is the day of the answer
    if u.intent == "refuse" and proposal == "reattempt" and _CONDITION.search(t) and not ideas.LEADING_NO.search(t):
        return "unclear"  # "evening is ok, but not if it rains"
    if _NOT_ANY_MORE.search(t):
        if proposal == "rto" and ip.brings(t):
            return "reattempt"  # "I had agreed, but bring it to me after all"
        return "no"  # "I had said yes, but changed my mind"
    if proposal == "rto" and u.intent in ("abuse", "refuse", "unclear", "no"):
        if ideas.NO_RETURN.search(t):
            return "keep_order"  # "return?? are you mad, I have been waiting": anger about the return, not at us
        if ideas.LEADING_NO.search(t) and _NEEDS.search(ideas.LEADING_NO.sub(" ", t)):
            return "keep_order"  # "no no, I need that book"
    if u.intent in ("unclear", "yes") and not timed and (ideas.LEADING_NO.search(t) or _STARTS_WITH_NO.search(t)) and not _CONDITION.search(t):
        return "no"  # "no, we are out that day": whatever the reason is
    if u.intent == "refuse" and proposal != "rto" and ideas.LEADING_NO.search(t):
        from app.agents.nlu_rules import classify
        rest = classify(ideas.LEADING_NO.sub(" ", t))
        if rest.intent != "refuse" and "refuse" not in rest.flags and len(t.split()) > 3:
            return "reattempt" if timed else "no"  # "no, I'll pay at the door": the link is turned down, not the parcel
    if u.intent == "refuse" and proposal == "rto" and (u.date or "again" in u.flags) and ideas.LEADING_NO.search(t):
        return "reattempt"  # "no, bring it again tomorrow"
    if u.intent in ("yes", "unclear", "no", "refuse", "prepaid", "no_cash", "keep_order", "reattempt", "off_topic") or (u.intent in ("address", "abuse") and clauses.rejects(t, proposal)):
        either_day = "other_day" in u.flags and not timed and u.intent == "reattempt"  # Tamil "or" ends like an "if"
        own = u.intent == FITTING.get(proposal)
        if _CONDITION.search(t) and not either_day and not clauses.rejects(t, proposal) and (own or not timed) and not ideas.LEADING_NO.search(t):
            return "unclear"  # "if it is not here by then, send it back": nothing to act on now
        if own and not timed and (_ASKS.search(t) or _TELL_FIRST.search(t)) and not clauses.rejects(t, proposal):
            return "unclear"  # "is there a charge for cancelling?", "when does the link come?"
        if proposal == "prepaid" and NAMES_LINK.search(t) and _WHEN.search(t):
            return "unclear"  # "when does the link come?" is no wish for another delivery day
        if _EITHER.search(t):
            return "unclear"  # "do it or don't, it's my mother's parcel"
        if proposal == "prepaid" and (ideas.LATER_ANSWER.search(t) or (u.intent == "prepaid" and ip.UNDECIDED.search(t))):
            return "unclear"  # "my son will be home soon, I'll ask and tell you"
        if clauses.rejects(t, proposal):
            if (timed or {"again", "other_day"} & set(u.flags)) and not (proposal == "reattempt" and not timed):
                return "reattempt"
            return "keep_order" if u.intent == "keep_order" and proposal == "rto" else "no"
        if proposal != "rto" and u.intent == "refuse" and len(t.split()) <= 3 and ideas.LEADING_NO.search(t.split(" ", 1)[-1]):
            return "no"  # "I don't want all that", said about the payment link or the slot
        if proposal == "rto" and ideas.LEADING_NO.search(t) and ip.wants_it(t):
            return "keep_order"
    return "unclear" if u.intent == "yes" else u.intent


def _confirms(t: str, proposal: str) -> bool:
    if re.search("[?？؟]", t) or not ip.fits(t, proposal) or ip.refuses_consent(t) or _ALONE.search(t):
        return False
    if ip.explicit_consent(t) and _yes(t):
        return True
    if not _CLEAR_YES.search(t):
        if not (proposal in _INSTRUCTS and _INSTRUCTS[proposal].search(t)):
            return False
        t = _INSTRUCTS[proposal].sub(" ", t)
    if proposal in ACTION and ip.only_agreement(_FILLER.sub(" ", ACTION[proposal].sub(" ", t))) and not _ALONE.search(ACTION[proposal].sub(" ", t)):
        return True
    rest = REMARKS.get(proposal, REMARKS["address_update"]).sub(" ", t)
    if ip.only_agreement(_FILLER.sub(" ", rest)):
        return True
    # the action, a supporting remark and a courtesy in one message: "yep, bring it over, I'll be waiting, thanks"
    if proposal in ACTION:
        rest = ACTION[proposal].sub(" ", clauses.without_courtesy(rest))
        return ip.only_agreement(_FILLER.sub(" ", rest)) and not _ALONE.search(rest)
    return False
