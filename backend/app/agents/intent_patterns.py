"""Meaning-level patterns for intents that people word in many ways.

The lexicons in nlu_rules.py list fixed phrases. That works for days, slots and payment words, but "I did not
order this", "I have no cash", "let me talk to a person" and "will it rain?" have endless wordings. Here each
is described by its parts instead: a negation bound to an ordering verb, a negation bound to a money word, a
talking verb aimed at a person, a topic asked about in a question. Each pattern stays inside one clause (it
never crosses punctuation), and the words allowed between the parts are limited, so that "I have not received
my order" is not a refusal and "no problem paying cash" is not a lack of cash.

Input: lower-cased, NFC-normalised text with straight apostrophes (nlu_rules._norm).
"""
from __future__ import annotations

import re

W = r"[^\s,.!?;:।]+"  # one word of any script (\w would split Devanagari and Tamil at the vowel signs)


def gap(n: int, unless: str = "") -> str:
    """Up to n words, none of which starts with one of the `unless` alternatives."""
    guard = rf"(?!(?:{unless}))" if unless else ""
    return rf"(?:{guard}{W}\s+){{0,{n}}}"


def _any(*patterns: str) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in patterns))


NAHI = r"(?:nahi|nahin|nhi|nahee|nai)"
NAHI_HI = r"(?:नहीं|नही|नहि)"

# ------------------------------------------------- "I did not order this" / "it is not mine"
_FILL_EN = r"(?:(?:ever|even|actually|really|personally|knowingly)\s+)*"
_NOT_DONE_EN = r"\b(?:(?:did|have|has|had)n'?t|(?:did|have|has|had)\s+not|never)\s+" + _FILL_EN
_FILL_HING = r"(?:(?:maine|mene|main|mai|humne|hum|ye|yeh|toh|to|hi|bhi|kabhi|kisi|kisine|ne|koi)\s+)*"
_FILL_HI = r"(?:(?:मैंने|मैने|हमने|तो|ही|भी|यह|ये|कभी|कोई|किसी|ने)\s+)*"
_ORDER_HI = r"(?:ऑर्डर|आर्डर|ऑडर)"
_FILL_TA = r"(?:(?:நான்|நாங்கள்|நாங்க|எதுவும்|எதையும்|யாரும்|இதை|இந்த|எந்த)\s+)*"
_MANG_HING = r"(?:mang(?:a|wa|va)y[ai]|khar[ie]+d[ai])"
_MANG_HI = r"(?:मं?ँ?ग(?:वा|ा)य[ाी]|मं?ँ?गवाई|ख़?रीदा)"
# Tamil nouns change their last letter with the case ending (ஆர்டர், ஆர்டரை, ஆர்டருக்கு), so match the stem.
_ORDER_TA = r"ஆர்டர\S*"
_PARCEL_TA = r"பார்சல\S*"
# The customer's identity, not their address or card: those have their own flows.
_MINE_EN = r"(?:(?:phone|mobile|cell|contact)\s+)?(?:number|name|account|phone|mobile|identity|id|details|email)"
IDENTITY_MISUSED = _any(
    r"\b(?:someone|somebody|some\s+(?:person|stranger)|a\s+stranger|another\s+person|a?\s*(?:scammer|fraudster))\s+(?:else\s+)?"
    r"(?:(?:has|have|had|is|was|must|may|might|been|probably)\s+)*(?:mis)?us(?:ed|ing)\s+my\s+" + _MINE_EN
    + r"\b(?!\s+to\s+(?:call|reach|contact|talk|pay))",
    r"\bmy\s+" + _MINE_EN + r"\s+(?:has\s+been|have\s+been|was|were|is\s+being|got)\s+(?:misused|stolen|hacked)\b",
    r"\bkis[iy]\s*ne\s+" + gap(2) + r"(?:mera|mere|meri)\s+(?:number|no|naam|account|phone|mobile|id|details)\s+" + gap(3, NAHI)
    + r"(?:use|istemal|istemaal|istamal|misuse)\b",
    r"किसी\s*ने\s+" + gap(2) + r"मेर[ाेी]\s+(?:नंबर|नम्बर|नाम|अकाउंट|खाते|फोन|फ़ोन|मोबाइल|आईडी)\s+" + gap(3, NAHI_HI)
    + r"(?:इस्तेमाल|उपयोग|प्रयोग|यूज)",
    r"யாரோ\s+" + gap(2) + r"(?:என்|என்னுடைய)\s+(?:மொபைல்\s+|போன்\s+)?(?:நம்பர|எண்|பெயர|பேர|அக்கவுண்ட|கணக்க)\S*\s+" + gap(2)
    + r"(?:பயன்படுத்தி|உபயோகி|யூஸ்)",
)
_NEG_TA = r"(?:வில்லை|வில்ல|லை|ல)(?:யே|ங்க)?(?=[\s,.!?]|$)"
SOMEONE_ELSES = _any(  # the parcel belongs to another person
    r"(?<!address )(?<!number )\b(?:meant|intended|addressed|belongs?|supposed)\s+(?:to\s+(?:go\s+|be\s+)?|for\s+)(?:to\s+|for\s+)?"
    r"(?:someone|somebody|another|a\s+different|some\s+other)\b",
    r"\bwrong\s+(?:person|customer|recipient)\b",
    r"\b(?:parcel|order|package|saman|samaan|ye|yeh)\s+" + gap(2, "address|pata|number|ghar")
    + r"kisi\s+(?:aur|dusre|doosre)\s+(?:ka|ke\s+liye)\s+(?!address|pata|number|ghar)",
    r"(?:पार्सल|ऑर्डर|सामान|ये|यह)\s+" + gap(2, "पता|नंबर|घर") + r"किसी\s+(?:और|दूसरे)\s+(?:का|के\s+लिए)(?!\s+(?:पता|नंबर|घर))",
    r"(?:பார்சல|ஆர்டர|இது)\S*\s+" + gap(2, "முகவரி|நம்பர") + r"(?:வேறு|வேற)\s*(?:ஒருவர|ஒருத்தர|யாரோ|யாருக்கோ)",
)
NO_LONGER_NEEDED = _any(
    r"\b(?:don't|do\s+not|no\s+longer|didn't|never)\s+(?:really\s+|actually\s+)?(?:need|require)\s+"
    r"(?:it|this|that|the\s+(?:parcel|order|package|item|product)|any\s?more)\b(?!\s+(?:today|now|before|until|to))",
    r"\bno\s+(?:need|use)\s+(?:of|for)\s+(?:it|this|the\s+(?:parcel|order|package|item|product))\b",
    r"\b(?:iski|uski|(?:is|parcel|order|saman|samaan)\s+ki|ab|mujhe)\s+" + gap(1) + r"zarurat\s+" + gap(1) + r"(?:nahi|khatam)\b",
    r"(?:इसकी|उसकी|(?:पार्सल|ऑर्डर|सामान)\s+की|अब|मुझे)\s+" + gap(1) + r"(?:ज़रूरत|ज़रूरत|जरूरत)\s+" + gap(1) + r"(?:नहीं|नही|खत्म)",
    r"(?:இது|இந்த|பார்சல\S*|ஆர்டர\S*|பொருள\S*)\s+" + gap(2) + r"(?:தேவை\s*(?:யில்லை|யில்ல|இல்லை|இல்ல)|தேவைப்படாது|வேணாம்)",
    r"\b(?:return|take|send)\s+(?:this|that|the|my)\s+(?:parcel|order|package|item|product)\s+back\b",
    r"\breturn\s+(?:this|that|the|my)\s+(?:parcel|order|package|item|product)\b",
    r"\b(?:return|wapas)\s+(?:kar\s*(?:do|de|dijiye|dena)|le\s+(?:lo|lijiye|jaiye))\b",
    r"(?:वापस|रिटर्न)\s+(?:कर\s*(?:दो|दें|दीजिए)|भेज\s*(?:दो|दें|दीजिए)|ले\s+(?:लो|लीजिए))",
    r"(?<!\S)चाहिए\s+(?:ही|भी)\s+नहीं|\bchahiye\s+(?:hi|bhi)\s+nahi\b",
    r"\b(?:saman|samaan|parcel|order|ye|yeh|ise|isko|mujhe)\s+" + gap(2) + r"lena\s+hi\s+nahi\b(?!\s+aata)|(?:सामान|पार्सल|ऑर्डर|ये|यह|इसे|मुझे)\s+" + gap(2) + r"लेना\s+ही\s+नहीं|(?:பார்சல்|பொருள்|சாமான்)\S*\s+" + gap(2) + r"வாங்கவே\s+(?:போறதில்ல|மாட்ட)",
    r"\b(?:lene|rakhne|mangane)\s+ka\s+(?:mood|mann?|iraada)\s+(?:hi\s+)?nahi|(?:लेने|रखने)\s+का\s+(?:मूड|मन|इरादा)\s+(?:ही\s+)?नहीं|\bwapsi\s+(?:kar|karwa)\s*(?:do|dijiye|dena|o)\b|वापसी\s+(?:कर|करवा)\s*(?:दो|दीजिए|दें)|(?:लौटा|वापस)\s+ले\s+जा(?:ए|एँ|ओ|इए|ना)?",
    r"\b(?:hata|hatwa|nikaal|nikal)\s+(?:do|dijiye|dena)\s+(?:order|parcel)|\b(?:order|parcel)\s+(?:hata|hatwa)\s*(?:do|dijiye|dena)|(?:ऑर्डर|पार्सल)\s+(?:हटा|हटवा)\s*(?:दो|दीजिए)|\b(?:mood|mann?)\s+nahi\s+(?:hai\s+)?(?:lene|rakhne)\s+ka",
    r"\b(?:don\'t|do\s+not|no\s+longer)\s+(?:need|want)\s+(?:the|this|that|your)\s+(?:thing|stuff|product|item|parcel|order|package)\b",
)
# "Don't cancel it" contains "cancel" and means the opposite
KEEP_ORDER = _any(
    r"\b(?:don't|do\s+not|never|not)\s+(?:(?:want|wish|going|to|please|ever)\s+)*(?:cancel|return)\b",
    r"\b(?:don't|do\s+not)\s+(?:(?:want|to|please)\s+)*(?:send|take)\s+(?:it|this)\s+back\b",
    r"\b(?:cancel|return|wapas)\s+" + gap(1) + r"(?:mat|na|nahi)\s+(?:kar|bhej|le)",
    r"(?:रद्द|कैंसल|रिटर्न|वापस)\s+" + gap(1) + r"(?:मत|न|नहीं)\s+(?:कर|कीजि|भेज|ले)",
    r"(?:ரத்து|கேன்சல்|ரிட்டர்ன்|திருப்பி)\s+(?:செய்ய|பண்ண|அனுப்ப)\s*(?:வேண்டாம்|வேணாம்|ாதீங்க|ாதீர்கள்)",
    r"(?:ரத்து|கேன்சல்|ரிட்டர்ன்|திருப்பி)\s+(?:செய்யாத|பண்ணாத|அனுப்பாத)",
    r"(?:लौटाना|लौटाओ|वापस\s+(?:करना|भेजना|ले\s+जाना))\s+(?:मत|नहीं)|(?:मत|न)\s+लौटा", r"\b(?:lautana|wapas\s+(?:karna|bhejna|le\s+jana))\s+(?:mat|nahi)\b|\bmat\s+lauta", r"(?:திருப்பி|ரிட்டர்ன்|கேன்சல்|ரத்து)\s+" + gap(1) + r"(?:அனுப்ப|பண்ண|செய்ய)?க்?\s*கூடாது",
    r"\b(?:don\'t|do\s+not|never)\s+(?:ship|send|take|give)\s+(?:it|this|the\s+\w+)\s+back\b|\bsaid\s+nothing\s+about\s+(?:return|cancel)\w*",
)
WANTS_IT = _any(
    r"\b(?:i|we)\s+(?:(?:still|do|actually|really|also)\s+)*(?:want|need)\s+(?:it|this|(?:the|my|this)\s+(?:parcel|order|package|item))\b"
    r"(?!\s+(?:to\s+be\s+)?(?:return|cancel|refund|back|gone|taken))",
    r"\b(?:parcel|order|saman|samaan|yeh|ye)\s+" + gap(1, "nahi|mat") + r"chahiye\b(?!\s+(?:(?:hi|bhi)\s+)?nahi)",
    r"(?:पार्सल|ऑर्डर|सामान|यह|ये)\s+" + gap(1, "नहीं|मत") + r"चाहिए(?!\s+(?:(?:ही|भी)\s+)?नहीं)",
    r"(?:பார்சல்|ஆர்டர்|இது)\s+" + gap(1) + r"வேண்டும்",
    r"\bmujhe\s+(?:(?:to|toh|ye|yeh|wo|woh)\s+)*chahiye\b(?!\s+(?:(?:hi|bhi)\s+)?nahi)",
    r"(?:எனக்கு\s+)?(?:அது|இது|பார்சல்|ஆர்டர்)\s+" + gap(1) + r"வேணும்|(?:मुझे\s+)?(?:उसकी|इसकी)\s+(?:ज़रूरत|जरूरत)\s+है|मुझे\s+(?:ज़रूरत|जरूरत)\s+है", r"\b(?:rakhna|rakhni)\s+hai\b(?!\s+ya\b)|(?:रखना|रखनी)\s+है(?!\s+या)",
)
NOT_ORDERED = _any(
    # English
    # "not something I bought", but not "not what I ordered": that is a wrong item, a different complaint
    r"\b(?:not|isn'?t|wasn'?t)\s+(?:something|anything)\s+(?:that\s+)?(?:i|we)(?:'ve|\s+have|\s+had|\s+would|'d)?\s+" + _FILL_EN
    + r"(?:order(?:ed)?|bought|buy|purchased?|booked|requested|asked\s+for)\b",
    _NOT_DONE_EN + r"(?:order(?:ed)?|buy|bought|purchased?)\b",
    _NOT_DONE_EN + r"(?:placed?|ma[dk]e|booked?|put|gave|give|requested?|authori[sz]ed?)\s+"
    r"(?:(?:in|any|this|that|the|such|an?|for)\s+)*(?:order|purchase|booking|it|this|that|anything)\b(?!\s+(?:to|for)\b)",
    r"\b(?:nobody|no\s+one|none\s+of\s+us)\s+" + gap(4) + r"(?:ordered|bought|booked|placed)\b",
    r"\b(?:someone|somebody)\s+else\s+" + gap(3) + r"(?:ordered|placed|booked|bought)\b",
    r"\b(?:ordered|placed|booked|bought)\s+by\s+(?:someone|somebody)\s+else\b",
    r"\b(?:not|isn'?t|wasn'?t)\s+(?:my|our)\s+(?:order|parcel|package|purchase)\b",
    r"\b(?:order|parcel|package|this|that|it)(?:'s|\s+is|\s+was)?\s*(?:not|n'?t)\s+(?:mine|ours)\b",
    r"\bwithout\s+my\s+(?:permission|knowledge|consent|approval)\b",
    r"\bunauthori[sz]ed\s+(?:order|purchase|booking)\b",
    r"\b(?:don'?t|do\s+not)\s+recogni[sz]e\s+" + gap(2) + r"(?:order|parcel|package|purchase)\b",
    # Hinglish
    r"\border\s+" + _FILL_HING + NAHI + r"\s+(?:hi\s+)?(?:kiya|kia|kiye|kari|kara|karaya|karwaya|diya|dala)\b",
    NAHI + r"\s+(?:kiya|diya)\s+(?:tha\s+)?" + _FILL_HING + r"order\b",
    r"\b" + NAHI + r"\s+(?:hi\s+)?" + _MANG_HING + r"\b", r"\b" + _MANG_HING + r"\s+(?:hi\s+|toh\s+)?" + NAHI + r"\b",
    r"\bkis[iy]\s+(?:aur|or|dusre|doosre)\s+ne\s+" + gap(3) + r"(?:order|kiya|kia|" + _MANG_HING + r")\b",
    r"\b(?:mera|hamara|humara)\s+(?:order|parcel)\s+" + NAHI + r"\s+(?:hai|h|tha)\b",
    r"\b(?:order|parcel)\s+(?:mera|hamara|humara)\s+" + NAHI + r"\b",
    # Hindi
    _ORDER_HI + r"\s+" + _FILL_HI + NAHI_HI + r"\s+(?:ही\s+)?(?:किया|की|दिया|करवाया|कराया|डाला)",
    NAHI_HI + r"\s+(?:किया|दिया)\s+(?:था\s+)?" + _FILL_HI + _ORDER_HI,
    NAHI_HI + r"\s+(?:ही\s+)?" + _MANG_HI, _MANG_HI + r"\s+(?:ही\s+|तो\s+)?" + NAHI_HI,
    r"किसी\s+(?:और|दूसरे)\s+ने\s+" + gap(3) + r"(?:" + _ORDER_HI + r"|किया|" + _MANG_HI + r")",
    r"मेरा\s+(?:" + _ORDER_HI + r"|पार्सल)\s+" + NAHI_HI, r"(?:" + _ORDER_HI + r"|पार्सल)\s+मेरा\s+" + NAHI_HI,
    # Tamil
    _ORDER_TA + r"\s+" + _FILL_TA + r"(?:செய்யவில்லை|செய்யல|பண்ணவில்லை|பண்ணல|போடவில்லை|போடல)",
    r"(?:நான்|நாங்கள்|நாங்க)\s+" + gap(2) + _ORDER_TA + r"\s+" + _FILL_TA + r"(?:கொடுக்கவில்லை|கொடுக்கல|தரவில்லை)",
    r"(?:என்|என்னுடைய|எங்கள்|எங்களுடைய)\s+(?:" + _ORDER_TA + r"|" + _PARCEL_TA + r")\s+(?:இல்லை|இல்ல|அல்ல|கிடையாது)",
    # "வாங்க" is also "receive", so a parcel or money that was not received is not a refusal
    r"(?:நான்|நாங்கள்|நாங்க|எதுவும்|எதையும்|எதுவுமே)\s+" + gap(2, "பணம்|காசு|பார்சல|டெலிவரி|போன்")
    + r"(?:வாங்க|கேட்க|ஆர்டர்\s*(?:செய்ய|பண்ண|போட)|புக்\s*(?:செய்ய|பண்ண))" + _NEG_TA,
    r"(?:வேறு|வேற)\s+யாரோ\s+" + gap(3) + r"(?:ஆர்டர|செய்|பண்ண|போட்ட)",
    r"\bno\s+(?:such\s+)?(?:order|parcel|package|booking)\s+(?:is\s+|was\s+|exists\s+)?(?:under|in|on|by|from|with)\s+(?:my|our)\b", r"\b(?:mere|hamare)\s+(?:naam|number|account)\s+(?:se|par|pe|mein|me|ka)\s+(?:aisa\s+)?koi\s+(?:order|parcel)\s+(?:hi\s+)?nahi\b", r"(?:मेरे|हमारे)\s+(?:नाम|नंबर|खाते)\s+(?:से|पर|में|का)\s+(?:ऐसा\s+)?कोई\s+(?:ऑर्डर|आर्डर|पार्सल)\s+(?:ही\s+)?नहीं", r"(?:என்|எங்க)\s+(?:பேர்ல|பேருல|பெயரில்)\s+" + gap(2) + r"(?:ஆர்டர|பார்சல)\S*\s+" + gap(1) + r"(?:இல்ல|கிடையாது)", r"(?:எதுவும்|எதுவுமே|எதையும்|இதை|இத)\s+" + gap(1) + r"வாங்க(?:வே)?\s*(?:இல்லை|இல்ல|வில்லை|ல)|யாரோ\s+" + gap(3) + r"(?:பேர்ல|பேருல|பெயரில்)\s+" + gap(1) + r"(?:போட்டிரு|ஆர்டர்|புக்)",
    r"(?:எதுவும்|எதுவுமே|எதையும்|எதையுமே)\s+(?:ஆர்டர்|புக்)\s+(?:பண்ணவே|செய்யவே)\s*(?:இல்ல|வில்ல)",
    r"\b(?:kabhi|never|maine)\s+" + gap(4) + r"(?:app|website)\s+" + gap(2) + r"nahi\s+(?:ki|ban|hai|khol)\w*|\bnever\s+(?:even\s+)?(?:installed|used|opened|had)\s+" + gap(2) + r"(?:app|website)\b|ऐप\s+" + gap(3) + r"नहीं\s+(?:कि|है)|(?<!\S)ஆப்\S*\s+" + gap(2) + r"(?:இல்ல|இன்ஸ்டால்\s+பண்ண(?:ல|வே))",
    r"\b(?:order|parcel|saman|samaan)\s+(?:to\s+|toh\s+)?(?:mera|hamara|humara)\s+(?:hai\s+)?(?:hi\s+)?nahi\b|(?:ऑर्डर|पार्सल|सामान)\s+(?:तो\s+)?(?:मेरा|हमारा)\s+(?:है\s+)?(?:ही\s+)?नहीं|(?:ஆர்டர்|பார்சல்)\s+(?:என்னோடது|எங்களோடது|என்னுது)\s*(?:இல்ல|கிடையாது)",
)

# ------------------------------------------------- "I have no money now"
_MONEY_HING = r"(?:paise|paisa|paisey|pese|rupaye|rupay|rupees|cash|nagad)"
_MONEY_HI = r"(?:पैसे|पैसा|पैसों|रुपये|रुपए|नकद|नगद|कैश)"
_MONEY_TA = r"(?:பணம்|பணமே|காசு|காசே|கேஷ்|ரொக்கம்|ரொக்கப்\s*பணம்)"
_CANNOT = r"\b(?:can'?t|cannot|can\s+not|couldn'?t|unable\s+to|not\s+able\s+to|won'?t\s+be\s+able\s+to)\s+"
_NOT_LACK = (r"problem|dikkat|issue|tension|wapas|online|upi|gpay|दिक्कत|समस्या|परेशानी|वापस|ऑनलाइन|यूपीआई"
             r"|பிரச்சினை|பிரச்சனை|சிக்கல்|ஆன்லைன்|யுபிஐ")
CANNOT_PAY = _any(
    _CANNOT + r"(?:\w+\s+)?(?:pay|afford)\b(?!\s+(?:\w+\s+)?(?:online|by|via|through|with|using)\b)",
    r"\b(?:pay|payment|paisa|paise)\s+" + NAHI + r"\s+(?:kar|de|ho)\s+(?:sak|pa|paa)\w*",
    r"(?:भुगतान|पेमेंट)\s+" + NAHI_HI + r"\s+(?:कर|हो)",
    r"(?:பணம்|காசு|கட்டணம்)?\s*(?:செலுத்த|கட்ட)\s*(?:முடியாது|முடியவில்லை|முடியல|இயலாது|இயலவில்லை)",
)
_INCOME_EN = r"(?:salary|salaries|wages?|pay\s?check|pay\s?cheque|pension|stipend)"
_INCOME_HING = r"(?:salary|sallery|selary|pagaar|pagar|tankhwah|tankhwa|tankha|vetan|pension)"
_INCOME_HI = r"(?:सैलरी|सेलरी|तनख्वाह|तनख़्वाह|तनखा|वेतन|पगार|पेंशन)"
_INCOME_TA = r"(?:சம்பள|பென்ஷன|ஓய்வூதிய)\S*"
AWAITING_INCOME = _any(  # the money exists in the future only; said without any word for cash
    r"\b" + _INCOME_EN + r"\s+(?:(?:has|have|is|did)\s*(?:not|n'?t)|not)\s+" + gap(2)
    + r"(?:come|came|arrived?|credited|received|in|here|reached)\b",
    r"\b(?:have|has|did)(?:n'?t|\s+not)\s+" + gap(2) + r"(?:got|gotten|get|received?)\s+(?:my|our|the)\s+" + _INCOME_EN + r"\b",
    r"\b(?:have|has)(?:n'?t|\s+not)\s+(?:yet\s+)?been\s+paid\b",
    r"\b(?:waiting\s+(?:for|on)|until|till|before|after)\s+(?:(?:my|our|the|i|we|get)\s+)*(?:" + _INCOME_EN + r"|pay\s?day)\b",
    r"\b" + _INCOME_HING + r"\s+" + gap(3) + NAHI + r"\s+(?:aa?y[aie]|aai|aa|mil[ai]|hui|credit)\b",
    r"\b" + _INCOME_HING + r"\s+(?:aa?ne|milne)\s+(?:ke\s+baad|par|pe|do|tak)\b",
    _INCOME_HI + r"\s+" + gap(3) + NAHI_HI + r"\s+(?:आई|आयी|आया|मिली|मिला|हुई|क्रेडिट)",
    _INCOME_HI + r"\s+(?:आने|मिलने)\s+(?:के\s+बाद|पर|दो|तक)",
    _INCOME_TA + r"\s+" + gap(2) + r"(?:வரவில்லை|வரல|வரலை|கிடைக்கவில்லை|கிடைக்கல|போடவில்லை|போடல)",
    _INCOME_TA + r"\s+(?:வந்ததும்|வந்த\s*(?:பிறகு|பின்)|வந்தவுடன்|கிடைத்ததும்)",
)
TIGHT_MONEY = _any(  # said about the wallet, the hand or the bank instead of the cash
    r"\b(?:wallet|purse|pocket|bank\s+account)s?\s+(?:(?:is|are|was)\s+)?" + gap(1, "not") + r"empty\b", r"\bempty\s+(?:wallet|purse|pocket)s?\b",
    r"\b(?:tight|difficult|hard|rough)\b[^.!?]{0,30}?\b(?:money|cash|finance)\s*-?\s*wise\b", r"\bfinancially\s+" + gap(2, "not") + r"(?:tight|difficult|hard|rough|weak)\b",
    r"\bmoney\s+(?:is|'s|has\s+been)\s+" + gap(2, "not") + r"tight\b", r"\btight\s+(?:on|with|for)\s+(?:money|cash|funds)\b",
    r"\b(?:i'm|i\s+am|we're|we\s+are)\s+" + gap(1, "not") + r"broke\b",
    r"\b(?:can't|cannot|couldn't|could\s+not|unable\s+to|not\s+able\s+to|haven't|didn't)\s+(?:withdraw|withdrawn|arrange)\b",
    r"\bjeb\s+" + gap(2, "nahi") + r"kha+li\b", r"\b(?:haath|hath)\s+" + gap(2, "nahi") + r"(?:tight|tang)\b", r"\b(?:paise|paiso)\s+ki\s+(?:tangi|kami|dikkat)\b",
    r"जेब\s+" + gap(2, "नहीं") + r"खाली", r"हाथ\s+" + gap(2, "नहीं") + r"(?:तंग|टाइट)", r"पैसों?\s+की\s+(?:तंगी|कमी|दिक्कत)",
    _MONEY_TA + r"\s+" + gap(1) + r"(?:எடுக்க|புரட்ட)\s*(?:முடியாது|முடியவில்லை|முடியல)", r"(?:பர்ஸ்|கை)\s+" + gap(1) + r"காலி",
)
NO_CASH = _any(
    r"\b(?:no|without|out\s+of|short\s+(?:on|of)|low\s+on|not\s+enough|insufficient)\s+(?:\w+\s+)?(?:cash|money|funds)\b"
    r"(?!\s+(?:problem|issue))",
    r"\b(?:(?:do|did|does|have|has)n'?t|(?:do|did|does|have|has)\s+not|never|not)\s+"
    r"(?:have|had|got|get|gotten|carry|carrying|keep|arranged?|withdrawn?)\s+" + gap(3) + r"(?:cash|money|funds)\b",
    r"\b" + _MONEY_HING + r"\s+" + gap(3, _NOT_LACK) + r"(?:" + NAHI + r"|khatam|kam\s+(?:hai|hain|h|pad))\b",
    r"\b" + NAHI + r"\s+(?:hai|hain|h)\s+" + gap(3, _NOT_LACK) + _MONEY_HING + r"\b",
    _MONEY_HI + r"\s+" + gap(3, _NOT_LACK) + r"(?:" + NAHI_HI + r"|खत्म|ख़त्म|कम\s+(?:है|हैं|पड़))",
    NAHI_HI + r"\s+(?:है|हैं)\s+" + gap(3, _NOT_LACK) + _MONEY_HI,
    _MONEY_TA + r"\s+" + gap(3, _NOT_LACK) + r"(?:இல்லை|இல்ல|தீர்ந்து|குறைவாக)",
    r"(?:இல்லை|இல்ல)\s+" + _MONEY_TA,
)
# "I can't pay online": the word "online" is there, the wish is not
NOT_ONLINE = _any(
    r"\b(?:can'?t|cannot|can\s+not|don'?t|do\s+not|won'?t|unable\s+to|not\s+able\s+to)\s+"
    + gap(4, "cash|money|change|funds|but|so|can") + r"(?:online|upi|card|gpay|phonepe|paytm)\b",
    r"\b(?:online|upi|gpay|phonepe|paytm|card)\s+" + gap(2, "cash|pais|kar\\s+d|se\\s+kar") + NAHI + r"\b",
    r"(?:ऑनलाइन|यूपीआई)\s+" + gap(2, "नकद|पैसे|कैश") + NAHI_HI,
    r"(?:ஆன்லைனில்|ஆன்லைன்|யுபிஐ|(?:ஜிபே|ஜீபே|கூகுள்\s*பே|போன்பே|ஃபோன்பே|பேடிஎம்)\S*)\s+" + gap(2, "பணம்\\s+இல்|காசு") + r"(?:முடியாது|முடியவில்லை|முடியல|வேண்டாம்|இல்லை|இல்ல)",
)
ONLINE_WORD = re.compile(r"online|\bupi\b|gpay|google pay|phonepe|paytm|\bcard\b|\blink\b|net banking|ऑनलाइन|यूपीआई|लिंक"
                         r"|ஆன்லைன|யுபிஐ|லிங்க்|ஜிபே|ஜீபே|கூகுள்\s*பே|போன்பே|ஃபோன்பே|பேடிஎம்")

# ------------------------------------------------- "let me talk to a person"
_ROLE_EN = (r"(?:(?:person\s+|one\s+)?in[\s-]?charge|higher[\s-]?ups?|seniors?|human(?:\s+being)?|person|agent|officer|official|manager|supervisor|executive|representative|rep"
            r"|operator|staff|senior|boss|customer\s+(?:care|service|support)|support(?:\s+team)?|helpline"
            r"|(?:your|the)\s+(?:team|office))")
_SOMEONE_EN = r"(?:(?:some|any)(?:one|body))(?!\s+(?:at\s+home|in\s+my))"
_TALK_EN = r"(?:talk|speak|chat|discuss|connect|transfer|escalate|get\s+in\s+touch|put\s+me\s+through|get\s+me)"
_NO_TALK_EN = r"(?:not|n't|never|no\s+need\s+to)\s+(?:(?:want|need|wish|like|to)\s+)*(?:talk|speak|chat|discuss|connect|transfer)\b"
_ROLE_HING = (r"(?:insaan|insan|aadmi|admi|bande|banda|vyakti|adhikari|afsar|afsaro|officer|manager|supervisor|senior"
              r"|agent|executive|customer\s+care|staff|operator|team)")
_ROLE_HI = (r"(?:इंसान|इन्सान|आदमी|व्यक्ति|बंदे|अधिकारी|अधिकारियों|अफसर|अफ़सर|मैनेजर|सुपरवाइज़?र|सीनियर|कर्मचारी|एजेंट"
            r"|प्रतिनिधि|कस्टमर\s+केयर|ग्राहक\s+सेवा|टीम|स्टाफ)")
_ROLE_TA = (r"(?:மனித|அதிகாரி|மேலாளர|மேனேஜர|சூப்பர்வைசர|ஊழியர|பிரதிநிதி|நபர|ஏஜென்ட|முகவர(?!ி)|(?<!\S)ஆள(?:்|ு|ிட|ோட)|கஸ்டமர்\s+கேர"
            r"|வாடிக்கையாளர்\s+சேவை|உங்கள்\s+குழு|உங்க\s+டீம)")
_ANYONE_TA = r"(?:யாரிட|யாருட|யாராவ|யார்கிட்ட|யாருகிட்ட|ஒருவரிட|ஒருவருட|ஒருத்தர்)"
_BAAT_DONE = r"nahi|nahin|nhi|mat|ki\b|hui|kar\s+(?:li|ke|chuk)|karke"
HUMAN_REQUEST = _any(
    r"\b" + _TALK_EN + r"\s+" + gap(4, "my|nobody") + r"(?:" + _ROLE_EN + r"|" + _SOMEONE_EN + r")\b",
    # being handed on, by whatever verb; "hand this parcel to the staff" is about the parcel
    r"\b(?:pass|put|hand|forward|refer|redirect|route|direct|patch|move|send|take)\s+(?:me|us|my\s+(?:case|complaint|issue|call|query))\s+"
    + gap(4, "my") + r"(?:" + _ROLE_EN + r"|" + _SOMEONE_EN + r")\b",
    r"\bhave\s+a\s+(?:\w+\s+)?(?:word|chat|talk|call|conversation)\s+with\s+" + gap(3, "my") + r"(?:" + _ROLE_EN + r"|" + _SOMEONE_EN + r")\b",
    r"\b(?:can|could|please|have|get|let|want|need|ask)\s+" + gap(4, "not|my|no") + r"(?:" + _ROLE_EN + r"|" + _SOMEONE_EN + r")\s+"
    + gap(2, "not") + r"(?:call|ring|phone|contact)\s+(?:me|us|back)\b",
    r"\b(?:any|some)(?:one|body)\s+" + gap(4) + r"(?:talk|speak|chat|discuss)\b",
    r"\b(?:want|need|give\s+me|prefer)\s+(?:(?:an?|the|some|your|to|see|real|actual|live|proper|senior)\s+)*"
    r"(?:human|officer|manager|supervisor|representative|operator|(?:real|actual|live)\s+(?:person|agent))\b",
    r"\b" + _ROLE_HING + r"\s+" + gap(2) + r"(?:se|sai)\s+" + gap(2, _BAAT_DONE) + r"(?:baat|baath|bat|talk)\s+(?!" + _BAAT_DONE
    + r")" + gap(1, _BAAT_DONE) + r"(?:kar|ho\s+sak|chah)",
    r"\bkis[iy]\s+se\s+(?:bhi\s+)?(?:baat|baath|talk)\s+(?!" + _BAAT_DONE + r")(?:kar|ho\s+sak|chah)",
    r"\b" + _ROLE_HING + r"\s+(?:se|ko)\s+" + gap(1, "nahi|mat") + r"(?:connect|transfer|jod|milwa|milva)",
    r"\bmujhe\s+(?:koi\s+|ek\s+|asli\s+)*(?:insaan|insan|officer|manager|adhikari)\s+chahiye\b",
    r"(?:" + _ROLE_HI + r"|किसी)\s+" + gap(3, "नहीं|मत") + r"से\s+" + gap(2, "नहीं|मत")
    + r"(?:बात\s+(?!नहीं|मत|की\b|हुई)(?:कर(?!\s*(?:ली|के|चुक))|हो\s+सक)|जोड़|मिलवा|कनेक्ट)",
    r"(?:" + _ROLE_TA + r"|" + _ANYONE_TA + r")\S*\s+" + gap(3) + r"(?:பேச(?:ணும்|னும்|லாமா|\s+(?:வேண்டும்|முடியுமா|விரும்புகி|அனுமதி))"
    r"|இணை(?:க்க|யுங்|ங்க|ச்ச)|கனெக்ட்|தொடர்பு\s+கொள்ள\s+(?:வேண்டும்|முடியுமா))",
    r"(?:மனிதர்|அதிகாரி|மேலாளர்|மேனேஜர்)\s+(?:வேண்டும்|வேணும்|தேவை)",
)
_BOSS_HING = r"(?:bade\s+(?:sahab|saab|sahib|officer|adhikari)|boss|malik|manager|supervisor|senior|officer|adhikari)"
_TELL_TA = r"(?:பண்ண|போட|பேச|அடிக்க)\s*(?:சொல்லு|சொல்ல\s*(?:முடியுமா|வேண்டும்|ணும்))"
CONTACT_REQUEST = _any(  # asking for the boss's number, or for someone to call: a person is wanted, with no "talk" in it
    r"\b" + _BOSS_HING + r"\s+(?:ka|ki)\s+" + gap(1) + r"(?:number|contact)\s+" + gap(1, "nahi") + r"(?:do|de|dedo|dijiye|dena|bhej\w*|batao|bataiye|chahiye|milega)\b",
    r"\b(?:give|send|share|tell|have|get)\s+(?:me\s+)?" + gap(2, "my") + r"(?:manager|supervisor|boss|officer)(?:'s|s)?\s+(?:\w+\s+)?(?:number|contact)\b",
    r"(?:बड़े\s+साहब|मैनेजर|सुपरवाइजर|अधिकारी|अफसर)\s+का\s+" + gap(1) + r"(?:नंबर|नम्बर)\s+" + gap(1, "नहीं") + r"(?:दो|दें|दे|दीजिए|बताओ|बताइए|चाहिए|भेज)",
    r"(?:மேலாளர|மேனேஜர|அதிகாரி|பாஸ)\S*\s+" + gap(1) + r"(?:நம்பர்|எண்)\s+" + gap(1) + r"(?:கொடு|குடு|சொல்லு|தாங்க|வேணும்|வேண்டும்)",
    r"\bkis[iy]\s+(?:ko|se)\s+(?:bol\w*|kah\w*|keh\w*)\s+" + gap(3, "nahi|mat") + r"(?:call|phone)\s+(?:kar)",
    r"किसी\s+(?:को|से)\s+(?:बोल|कह)\S*\s+" + gap(3, "नहीं|मत") + r"(?:कॉल|फोन|फ़ोन)\s+कर",
    r"(?:" + _ROLE_TA + r"|" + _ANYONE_TA + r"|யாரையாவது)\S*\s+" + gap(3, "டெலிவரி|வரும்|முன்") + r"(?:கால்|போன்|ஃபோன்)\s+" + _TELL_TA,
)
NO_TALK = _any(  # talking refused, or already done
    _NO_TALK_EN,
    r"\b(?:baat|baath)\s+(?:nahi|nahin|nhi|mat|hui|ho\s+(?:gayi|gyi|chuki)|kar\s+(?:li|chuk))",
    r"बात\s+(?:नहीं|मत|हुई|हो\s+(?:गई|गयी|चुकी)|कर\s+(?:ली|चुक))", r"பேச\s*(?:வேண்டாம்|விரும்பவில்லை|மாட்டேன்)",
)
NOT_A_BOT = _any(  # "I don't want to talk to a bot" is a request for a person, although it negates the talking
    r"(?:not|n't|instead\s+of|tired\s+of)\s+(?:(?:want|like|to|be|talk|talking|speak|speaking|chat|chatting|with|an?|the|this)\s+)*"
    r"(?:bot|chatbot|robot|machine|computer)\b",
)

# ------------------------------------------------- a question about something else
# The list below names subjects. These are shapes: help with schoolwork or writing, a recommendation, a market price.
_ASK_FOR = r"(?:suggest|recommend)"
_COMMODITY = (r"(?:gold|silver|petrol|diesel|fuel|lpg|onions?|tomato(?:es)?|vegetables?|bitcoin|dollar|euro|shares?|stocks?|sensex|nifty"
              r"|sona|sone|chandi|pyaz|tamatar|sabzi)")
_COMMODITY_HI = r"(?:सोने|सोना|चांदी|चाँदी|पेट्रोल|डीज़?ल|गैस|प्याज|टमाटर|सब्ज़?ी|सब्जियों|डॉलर|शेयर)"
_COMMODITY_TA = r"(?:தங்க|வெள்ளி|பெட்ரோல|டீசல|வெங்காய|தக்காளி|காய்கறி|டாலர|பங்கு)"
_WORK = r"(?:home\s?work|assignment|essay|maths?|algebra|exam|thesis|school\s+project|cover\s+letter|resume)"
_OTHER_REQUEST = _any(
    r"\b(?:help|assist|solve|do|write|teach|explain|complete|finish|check)\s+" + gap(5) + _WORK + r"\b",
    r"\b" + _WORK + r"\s+" + gap(3) + r"(?:help|madad|karwa|karva|kara\s+do|likh|solve|sikha)",
    r"\b(?:write|compose|translate)\s+(?:(?:me|us|a|an|the|this|some|for)\s+)*(?:code|program|story|song|poem|speech|letter|sentence|email)\b",
    r"\b" + _ASK_FOR + r"\s+(?!" + gap(5) + r"(?:day|date|time|slot|address|option|way|payment)s?\b)\w+",
    r"\b" + _COMMODITY + r"\s+" + gap(2) + r"(?:rate|rates|price|prices|bhav|bhaav|daam|dam)\b",
    r"\b(?:rate|rates|price|prices|cost)\s+(?:of|for)\s+(?:(?:a|an|the|one|today's)\s+)*" + _COMMODITY + r"\b",
    r"(?:होमवर्क|गृहकार्य|निबंध|गणित|परीक्षा)\S*\s+" + gap(4) + r"(?:मदद|लिख|हल|सिखा|करवा|करा\s+द)",
    _COMMODITY_HI + r"\s+" + gap(2) + r"(?:भाव|दाम|रेट|कीमत|क़ीमत)",
    r"(?:ஹோம்வொர்க்|வீட்டுப்பாட|கட்டுரை|கணக்குப்?\s*பாட|கணித|தேர்வு)\S*\s+" + gap(4) + r"(?:உதவ|உதவி|எழுதி|சொல்லி)",
    _COMMODITY_TA + r"\S*\s+" + gap(2) + r"(?:விலை|ரேட்)",
)
HOW_TO_MAKE = _any(  # "how do you cook X": the verb decides, whatever X is
    r"\bhow\s+(?:do|to|can|should|does)\s+" + gap(3) + r"(?:make|cook|bake|prepare|draw|play|learn|grow)\b",
    r"\bkaise\s+(?:ban(?:a(?:te|ti|ta|na|o|un|ye|yen|en)|te|ti|ta)|pak(?:ate|ati|ana|aye)|khel(?:te|ti|na)|seekh\w*)\b", r"\bbanane\s+ka\s+tar[ie]+ka\b",
    r"कैसे\s+(?:बना|पका|खेल|सीख)", r"बनाने\s+का\s+तरीका",
    r"எப்படி\s+(?:செய்வது|செய்யணும்|செய்றது|செய்யறது|சமைப்பது|சமைக்க|பண்ணுவது|பண்றது|விளையாடு)",
)
_OUR_BUSINESS = _any(  # "how do I make the payment", "account kaise banate hain"
    r"\b(?:payment|pay|return|cancel\w*|change|complaint|link|upi|account|app|login|address|slot|refund|request|booking|appointment|sure)\b",
    r"भुगतान|पेमेंट|रिटर्न|वापस|रद्द|कैंसल|शिकायत|लिंक|खाता|अकाउंट|पता",
    r"பேமெண்ட்|பணம்|கட்டண|ரிட்டர்ன்|ரத்து|கேன்சல்|புகார்|லிங்க்|கணக்கு|முகவரி|மாற்ற",
)
_LANGUAGE = r"(?:french|english|hindi|tamil|telugu|kannada|malayalam|bengali|marathi|gujarati|punjabi|urdu|sanskrit|spanish|german|japanese|chinese|arabic|korean|russian|italian)"
_RIDE = r"(?:train|bus|flight|metro|ferry)"
GENERAL_QUESTION = _any(
    # translation of something else; "translate this/your message into Hindi" is about our own messages
    r"\btranslate\s+" + gap(12, "this|that|it\\b|your|message") + r"(?:in|into|to)\s+" + _LANGUAGE + r"\b",
    r"\bhow\s+(?:do|to|can|would)\s+" + gap(1) + r"say\s+" + gap(6) + r"in\s+" + _LANGUAGE + r"\b",
    r"\bko\s+" + _LANGUAGE + r"\s+(?:mein|me)\s+kya\s+(?:bol|kah|keh)",
    # timetables and fares of public transport
    r"\b(?:when|what\s+time)\s+" + gap(5, "you|courier") + _RIDE + r"\b", r"\b" + _RIDE + r"\s+" + gap(3) + r"(?:timings?|schedule|time\s?table|fare|tickets?)\b",
    r"\b" + _RIDE + r"\s+" + gap(1) + r"(?:kab|kitne\s+baje)\s+(?:hai|chalti|chalegi|jaati|jati|jayegi|nikalti|nikalegi|milegi)\b",
    r"(?:ट्रेन|रेलगाड़ी|फ्लाइट|मेट्रो)\s+" + gap(1) + r"(?:कब|कितने\s+बजे)", r"बस\s+(?:कब|कितने\s+बजे)\s+(?:है|चलती|जाती|मिलेगी|निकलती)",
    r"(?:பஸ்|பேருந்து|ட்ரெயின்|ரயில்|விமானம்|ஃப்ளைட்)\S*\s+" + gap(1) + r"(?:எத்தனை\s+மணி|எப்போ|எப்போது|டைம்|நேரம்|கட்டணம்)",
    # the calendar
    r"\b(?:is|are|when|which)\s+" + gap(5, "you|your|courier|office") + r"(?:public\s+|bank\s+|national\s+)?(?:holidays?|festivals?)\b",
    r"\bchh?utti\s+(?:kab\s+hai|hai\s+kya)\b", r"छुट्टी\s+(?:कब\s+है|है\s+क्या)", r"(?:விடுமுறை|லீவு?)\s+(?:எப்போ|எப்போது|இருக்கா)",
)
_BUSY_WITH = _any(  # "I'm at a movie, can we do 6 pm?": where the customer is, not what they ask about
    r"\b(?:at|in|watching|attending|playing|going\s+(?:to|for)|have|has|busy\s+with)\s+(?:(?:a|an|the|my|our|some)\s+)*"
    r"(?:movie|film|match|football|cricket|music|election|exam|train|bus|flight|metro)\b", r"\b(?:on|catching|catch|boarding)\s+(?:(?:a|an|the|my|our)\s+)*" + _RIDE + r"\b",
    r"\b(?:my|our|meri|mera|hamari|humari)\s+" + _RIDE + r"\b", r"\b(?:movie|film|match|cricket|exam|train|bus|flight|metro)\s+(?:dekh\s+rah|mein\s+h|me\s+h|hai\s+(?:mera|meri)|khel\s+rah)",
)
_TOPIC = _any(
    r"\b(?:the|a|any|your|big|festive|diwali|new\s+year|weekend)\s+sale\b(?!\s+(?:price|item|order))|\bsale\s+(?:kab|on|start|chal|lagi|hai)\b", r"(?:सेल|ऑफर\s+सेल)\s+(?:कब|चल|लगी|शुरू|है)|(?:சேல்|தள்ளுபடி\s+விற்பனை)\s+(?:எப்ப|எப்போ|இருக்கா|ஆரம்ப)",
    r"\b(?:weather|rain|raining|rainy|sunny|forecast|temperature|snow|storm|monsoon|cricket|ipl|football|match|movie|film|song"
    r"|music|recipe|joke|poem|horoscope|lottery|stock\s+market|share\s+market|gold\s+(?:price|rate)|petrol\s+price|election"
    r"|prime\s+minister|capital\s+of|who\s+won)\b",
    r"\b(?:baa?rish|mausam|garmi|thand|gaana|kahani|shayari|chutkula|chunav|kaun\s+jeeta)\b",
    r"बारिश|बरसात|मौसम|तापमान|क्रिकेट|फिल्म|फ़िल्म|गाना|चुटकुला|चुनाव|प्रधानमंत्री|राशिफल",
    r"மழை|வானிலை|வெயில்|வெப்பநிலை|கிரிக்கெட்|மேட்ச்|சினிமா|திரைப்பட|பாட்டு|ஜோக்|தேர்தல்|பிரதமர்",
)
_QUESTION = _any(
    r"\?", r"\bhow\s+(?:do|to|can)\b|\bkaise\b|कैसे", r"^\s*(?:will|is|are|was|does|do|did|can|could|would|what|what's|who|who's|which|when|where|how|why|tell\s+me|suggest|recommend|please|help|write|solve|translate)\b",
    r"\b(?:kya|kaun|kaunsi|kab|kitna|kitni|kitne|kaisa|kaisi|batao|bataiye|hogi|hoga|sunao)\b",
    r"क्या|कौन|कब|कितना|कितनी|कैसा|कैसी|बताओ|बताइए|होगी|होगा|सुनाओ",
    r"மா\s*$|யார்|என்ன|எப்போ|எப்படி|எவ்வளவு|சொல்லு",
)
_ABOUT_DELIVERY = _any(
    r"\b(?:deliver\w*|parcel|package|order|courier|shipment|reattempt|re-attempt|bring|send|drop|come|address)\b",
    r"\b(?:bhej\w*|aana|aao|aaoge|aayega|aa\s+(?:jao|jana|sakte)|le\s+aa\w*)\b",
    r"डिलीवर|पार्सल|ऑर्डर|आर्डर|कूरियर|भेज|आइए|आ\s+जा|आओगे|ले\s+आ", r"டெலிவரி|பார்சல|ஆர்டர|கூரியர|அனுப்பு|கொண்டு",
)

# ------------------------------------------------- STOP. Permanent for the customer, so the wording is kept tight:
# the negated thing must be the messages themselves ("don't send it today, text me first" is not an opt-out).
STOP_MESSAGES = _any(
    r"\b(?:don'?t|do\s+not|never|stop|please\s+stop)\s+(?:ever\s+)?(?:send(?:ing)?\s+)?(?:me\s+)?(?:any\s*more\s+|any\s+|more\s+)?"
    r"(?:of\s+)?(?:these\s+|those\s+|such\s+|your\s+)?(?:messages|texts|msgs|sms|sms's|whatsapps)\b",
    r"\bno\s+more\s+(?:messages|texts|msgs|sms)\b",
    r"\b(?:don'?t|do\s+not|never)\s+(?:ever\s+)?(?:contact|message|text|msg)\s+me\b(?!\s+(?:before|after|until|till|on|at|in|when|during))",
    r"\b(?:message|messages|msg|msgs|sms)\s+(?:mujhe\s+)?(?:mat|na|band)\s+(?:bhej|kar)\w*",
    r"\b(?:message|messages|msg|msgs|sms)\s+(?:bhejna|bhejne|karna|karne)\s+(?:ab\s+)?band\b",
    r"\bband\s+kar\w*\s+(?:ye\s+|yeh\s+|apne\s+)?(?:message|messages|msg|msgs|sms)\b",
    r"(?:मैसेज|मेसेज|संदेश|एसएमएस)\s+(?:भेजना|भेजने|करना|करने)\s+(?:अब\s+)?बंद",
    r"बंद\s+कर\S*\s+(?:ये\s+|यह\s+|अपने\s+)?(?:मैसेज|मेसेज|संदेश|एसएमएस)",
    r"(?:मैसेज|मेसेज|संदेश|एसएमएस)\s+(?:मुझे\s+)?(?:मत|न|ना|बंद)\s+(?:भेज|कर)",
    r"(?:மெசேஜ்|மெஸேஜ்|செய்தி|எஸ்எம்எஸ்)\S*\s+(?:எனக்கு\s+)?(?:அனுப்பாத|பண்ணாத|போடாத|செய்யாத|அனுப்புவதை\s+நிறுத்த)",
)


# ------------------------------------------------- consent. A "yes" makes the agent write to the TMS, so a message that
# contains a yes-word but negates it, doubts it or asks about it is not a yes; the agent asks again.
_YES_EN = r"(?:yes|sure|correct|right|ok|okay|confirm(?:ed)?|proceed|done|go\s+ahead)"
NOT_CONSENT = _any(
    r"(?:\bnot|n't|\bnever|\bcannot)\s+" + gap(2) + _YES_EN + r"\b",
    r"^\s*(?:is|are|was|did|do|does|have|has|what|why|how|when|who)\b.*\b" + _YES_EN + r"\b",
    r"\b(?:pretty|quite|fairly|almost|half)\s+sure\b",
    r"\b(?:let\s+me|i'?ll|i\s+will|need\s+to|have\s+to)\s+" + gap(1) + r"(?:confirm|check|ask|think|see)\b",
    r"^\s*(?:wait|hold\s+on|ruko|rukiye|रुको|रुकिए)\b", r"\b(?:maybe|perhaps|shayad)\b|शायद|ஒருவேளை",
    r"^\s*(?:no|nope|nah|nahi|nahin|nhi)\b(?!\s+(?:problem|issue|issues|worries|doubt|dikkat))",
    r"^\s*(?:नहीं|இல்லை|வேண்டாம்)(?=[\s,.!]|$)",
    r"\b(?:theek|thik|sahi|ok|okay|pakka|sure|confirm|correct|right|done)\s+" + gap(1) + r"(?:" + NAHI + r"|mat)\b",
    r"\bconfirm\s+kar\s*(?:ke|unga|ungi)\b",
    r"(?:ठीक|सही|पक्का|कन्फर्म)\s+" + gap(1) + r"(?:" + NAHI_HI + r"|मत)",
    r"சரி(?:யில்லை|யில்ல)|சரி\S*\s+" + gap(1) + r"(?:இல்லை|இல்ல|தெரிய|கிடையாது|அல்ல)",
)
# "pata nahi" is "I don't know"; "pata" on its own is "address"
DONT_KNOW = _any(r"\bpata\s+(?:hoga|hogi|tha)\b|पता\s+(?:होगा|होगी|था)", r"\bkya\s+pata\b|क्या\s+पता", r"\bpata\s+(?:hai|h|chal\w*|lag\w*|kar\w*)\b", r"पता\s+(?:चल|लग|कर)|पता\s+है\s*(?:क्या|ना|न)?(?=[\s?।]|$)", r"\bpata\s+" + NAHI + r"\b(?!\s+mil)", NAHI + r"\s+pata\b", r"पता\s+" + NAHI_HI + r"(?!\s+मिल)", NAHI_HI + r"\s+पता")


# A yes with a condition or an open decision: "yes, but my wife must agree first", "theek hai lekin abhi nahi"
UNDECIDED = _any(
    r"\b(\w{2,})\s+ya\s+(?:na|nahi|mat)\s+\w+|\b(?:kar\s+do|karo)\s+ya\b|(?:लूँ|लूं|लें|करूँ|करूं)\s+या\s+(?:न|ना|नहीं)|(?:வாங்கவா|பண்ணவா)\s+வேண்டாமா",
    r"\b(?:but|before|until|unless|undecided|decide|decided|thinking|if)\b", r"\b(?:lekin|magar|pehle|soch\w*|puch\w*|pooch\w*|agar)\b",
    r"\b(?:bilkul|absolutely|definitely|certainly)\s+(?:not|nahi)\b|(?:बिल्कुल|बिलकुल)\s+(?:भी\s+)?नहीं", r"\bya\s+nahi\b|या\s+नहीं|\b(?:to|time\s+to)\s+think\b|\bnot\s+yet\b|\bor\s+not\b|\b(?:mummy|papa|husband|wife|pati|patni|ghar\s*walo?n?)\s+se\s+" + gap(1) + r"(?:baat|puch|pooch)",
    r"\beither\b|\bwhatever\b|\bup\s+to\s+you\b|\bjo\s+(?:aapko|apko|tumhe|bhi)\b", r"जो\s+(?:आपको|आप|भी)", r"எதுவா\S*|உங்க\s+இஷ்டம்",
    r"लेकिन|मगर|पहले|सोच|पूछ|अगर", r"ஆனா|முடிவு|யோசி|கேட்டு",
    r"\b(?:bhai|papa|mummy|wife|husband|unko|unhe|usko|use)\s+(?:ko\s+)?(?:hi\s+)?(?:pata|maloom)\s+(?:hai|hoga|hogi)\b",
    r"\b(?:let\s+me|i\'ll|i\s+will|have\s+to|need\s+to)\s+" + gap(1) + r"(?:ask|check\s+with|talk\s+to)\b|\bnot\s+sure\s+(?:if|whether)\b",
    r"\b(?:samajh|samjh)\s+" + gap(1) + r"nahi\b|\b(?:i\s+am\s+|i\'m\s+|so\s+)?confused\b|समझ\s+(?:में\s+)?नहीं|புரியல",
    r"\bi\s+don\'t\s+know\s+(?:maybe|yet)\b|\bmaybe\s+" + gap(2) + r"or\s+(?:maybe\s+)?\b",
)
_NEGATED = _any(r"\b(?:not|never|no|nope|nahi|mat)\b|n't\b", r"नहीं|मत(?=[\s,.!]|$)", r"இல்லை|இல்ல(?=[\s,.!]|$)|வேண்டாம்|வேணாம்|வில்லை|ாதீங்க|ாதீர்கள்|முடியாது")
# "koi baat nahi" is not here: it also means "never mind"
_NO_WORRIES = _any(r"\bno\s+(?:problem|issue|issues|worries|doubt)\b", r"\bwhy\s+not\b", r"\bkoi\s+(?:dikkat|problem|issue)\s+nahi\b(?:\s+hai\b)?",
                   r"कोई\s+(?:दिक्कत|समस्या|परेशानी)\s+नहीं(?:\s+है)?", r"(?:பிரச்சனை|பிரச்சினை)\s*(?:இல்லை|இல்ல)")
AGREES = _any(  # agreement without a yes-word
    r"\b(?:sounds|looks)\s+good\b", r"\b(?:suits|suit)\s+(?:me|us)\b", r"\b(?:works|fine|good|perfect)\s+(?:for|with)\s+(?:me|us)\b", r"\bgo\s+for\s+it\b",
    r"^\s*(?:perfect|agreed|absolutely|definitely|certainly|of\s+course|fine|alright|i\s+agree)\b",
    r"\bkar\s+(?:dijiye|dijiyega|dena)\b", r"कर\s+(?:दीजिए|दीजिये|दो|दें)", r"(?:பண்ணுங்க|பண்ணிடுங்க|செய்யுங்க|செய்யுங்கள்|செஞ்சிடுங்க)",
    r"(?<!\S)(?:ஆமா|ஆமாங்க|ஓகேங்க|சரிதான்)(?=[\s,.!]|$)", r"^\W*(?:கண்டிப்பா|கண்டிப்பாக|நிச்சயமா|நிச்சயமாக)(?=[\s,.!]|$)", r"^\W*(?:chalega|manzoor|zaroor|haanji|hanji|yup|sure|great|surely|indeed)\b", r"^\W*(?:ज़रूर|जरूर|अवश्य|मंजूर|मंज़ूर)(?=[\s,.!]|$)",
)
# Remarks that go with a yes to one particular proposal. fits() makes sure they are not taken as a yes to another one.
AT_HOME = _any(
    r"\b(?:i'll|i\s+will|we'll|we\s+will)\s+be\s+(?:at\s+)?(?:home|there|available)\b",
    r"\b(?:(?:main|mai|hum)\s+)?ghar\s+(?:pe|par|pr)\s+(?:hi\s+)?(?:milunga|milungi|milenge|hu|hoon|hun|hain|rahunga|rahungi|rahenge|hunga|hungi|honge)\b",
    r"(?:(?:मैं|हम)\s+)?घर\s+(?:पर|पे)\s+(?:ही\s+)?(?:मिलूँगा|मिलूंगा|मिलूँगी|मिलूंगी|मिलेंगे|हूँ|हूं|हैं|रहूँगा|रहूंगा|रहूँगी|रहूंगी|रहेंगे|होऊँगा|होंगे)",
    r"வீட்(?:டுல|டில்|ல|லேயே|டுலயே)\s*(?:தான்\s+)?(?:இருப்பேன்|இருப்போம்|இருக்கேன்|இருக்கோம்)",
)
_THAT_DAY = _any(r"\bus\s+din\b|\b(?:on\s+)?that\s+day\b", r"उस\s+दिन", r"(?:அன்னைக்கு|அன்னிக்கு|அன்று)(?=[\s,.!]|$)")
# "Yes, send it back, I already bought one": the reason supports the return and takes nothing back
_HAVE_ONE = _any(r"\bi(?:'ve|\s+have)?\s+(?:already\s+|just\s+)?(?:picked|bought|got|purchased)\s+(?:one|another|another\s+one|the\s+same)(?:\s+up)?(?:\s+(?:from|at|in)\s+(?:a|the|another)\s+(?:local\s+)?(?:shop|store|market|mall))?\b",
                 r"\b(?:maine\s+)?(?:dusra|doosra|naya)\s+(?:le|kharid)\s+(?:liya|li)(?:\s+hai)?\b", r"(?:मैंने\s+)?(?:दूसरा|नया)\s+(?:ले|खरीद)\s+(?:लिया|ली)(?:\s+है)?", r"(?:வேற|வேறு)\s+(?:ஒன்னு|ஒண்ணு|ஒன்று)\s+வாங்கி(?:ட்டேன்|ட்டோம்|யாச்சு)")
_ONLY_CANCEL = _any(r"\b(?:cancel|return|wapas)\s+hi\s+(?:karna|karo|kar\s+do|kar\s+dijiye|karwana)\b", r"(?:कैंसल|रद्द|वापस|रिटर्न)\s+ही\s+(?:करना|करो|कर\s+दो|कर\s+दीजिए|करवाना)",
                    r"(?:கேன்சல்|ரத்து|ரிட்டர்ன்)\s+தான்\s+(?:பண்ணனும்|பண்ணணும்|பண்ணுங்க|பண்ணிடுங்க|செய்யணும்)")
_BACK = _any(r"\b(?:back|seller|return|cancel|cancellation|wapas|vapas)\b|\ble\s+ja\w*\b|\btake\s+(?:it|this|them|the\s+\w+)\b", r"वापस|रद्द|कैंसल|रिटर्न|लौटा|विक्रेता|(?<!\S)ले\s+जा", r"(?<![\u0B80-\u0BFF])ரத்து|கேன்சல்|ரிட்டர்ன்|திருப்பி")
_VISIT = _any(r"\b(?:deliver|delivery|bring|come|drop|aaiye|aaiyega|aao|aa\s+j\w+|le\s+aa\w*|laana|laiye|de\s+(?:jaiye|jaiyega|jao|jaana|jana))\b", r"डिलीवर|ले\s+आ|(?<!\S)दे\s+जा|(?<!\S)आ\s+जा|आइए|(?<!\S)लाइए|(?<!\S)लाओ", r"டெலிவரி|கொண்டு|வந்துடு|வந்துரு|வந்திடு|வரலாம்|குடுத்துடு|கொடுத்துடு")  # somebody comes: never a yes to a payment link
_BRING = _any(_VISIT.pattern, r"\b(?:send|deliver|delivery|bring|come|bhej\w*|bhijwa|la|lao|aa|aao)\b", r"भेज|(?<!\S)(?:ला|लाओ|आ|आओ)(?!\S)", r"அனுப்ப|அனுப்பு|கொண்டு|வாங்க|வரலாம்")
_PAY = _any(r"\b(?:link|online|upi|switch|pay|payment|gpay|phonepe|paytm|badal\s+(?:do|dijiye))\b", r"लिंक|ऑनलाइन|यूपीआई|फोनपे|जीपे|पेटीएम|बदल\s+(?:दो|दें|दीजिए)", r"லிங்க்|ஆன்லைன்|யுபிஐ|யூபிஐ|ஜிபே|மாத்தி|மாத்து")


def brings(t: str) -> bool:
    return bool(_VISIT.search(t))


def fits(t: str, proposal: str) -> bool:
    """Does the agreement talk about the action that was proposed? "Ok, send it" is not a yes to a return."""
    back, pay, visit = bool(_BACK.search(t)), bool(_PAY.search(t)), bool(AT_HOME.search(t) or _THAT_DAY.search(t))
    if proposal != "rto" and _HAVE_ONE.search(t):
        return False
    if proposal == "rto":
        return not (pay or visit or (_BRING.search(t) and not back))
    if proposal == "prepaid":
        return not (back or visit or (_VISIT.search(t) and not pay))
    if proposal == "reattempt":
        return not (back or pay)
    return not (back or pay or visit)


# Everything a confirmation may consist of. A write needs a message made of these words only.
_CONSENT_WORDS = frozenset("""
sab सब டன்
yes yeah yep yup ya yea correct right ok okay okk confirm confirmed sure go ahead proceed do it that that's this it's its is
please thanks thank you fine good great perfect sounds looks all works work for with me us i we agree agreed absolutely definitely
certainly of course exactly alright cool sir madam mam ma'am very so and the my then just return cancel cancellation back send take parcel order
delivery link online upi totally switch share done them seller ko suits suit us dear bro uncle aunty beta didi yaar aa bhijwa bhijwao aur and now by okie kk indeed surely fully whole thing entire haa hain bhai chalo pa jaldi quickly asap quick kardijiyega
bhejo bhejiye bhejdo kariye karie karwa karwao karna karo haanji hanji bilkool zaroor zarur shi sai sahi manjur yahi aisa
haan haa han ha ji sahi theek thik bilkul kar do karo dijiye dijiyega dena de hai hain na bhai bhaiya yeh ye wapas bhej le jao mujhe manzoor maaro maar maar
accha acha chalega pakka toh to aap kijiye
हाँ हां जी सही ठीक बिल्कुल कर दो दें दीजिए दीजिये है हैं भाई यह ये ओके पक्का कन्फर्म रद्द वापस भेज मंजूर मंज़ूर चलेगा अच्छा तो कीजिए करो आप यही विक्रेता को यार समय टाइम वही करना कहा में बदल बेटा बेटी अंकल आंटी दीदी भैया और भिजवा भिजवाइए आ जाओ जाइए ऑनलाइन लौटा यूपीआई रहेगा लिंक भेजो भेजिए कैंसल ज़रूर जरूर अवश्य करवा दीजिएगा मंज़ूर एकदम ठीके रिटर्न वही ऐसा ऐसे
ஆம் ஆமாம் ஆமா சரி ஓகே பண்ணுங்க பண்ணிடுங்க செய்யுங்க செய்யுங்கள் செஞ்சிடுங்க நன்றி சரிங்க ஆமாங்க தான் அது இது சார் மேடம் கன்ஃபர்ம் ரத்து
அனுப்புங்க அனுப்புங்கள் திருப்பி அனுப்பிடுங்க கொண்டு வாங்க லிங்க் கண்டிப்பா அப்படியே கேன்சல் கண்டிப்பாக தம்பி அண்ணா அக்கா ப்ரோ அதையே அதே செய்ங்க செய்ங்கள் உறுதி வசதி வரட்டும் அனுப்பி விடுங்க விடுங்கள் எனக்கு அப்பவே அப்போவே வரலாம் ஆன்லைன் ஆன்லைனுக்கு மாத்துங்க மாத்திடுங்க நிச்சயமா நிச்சயமாக சரிதான் பண்ணிருங்க பண்ணிருங்கள் அனுப்பிருங்க ஆமாம்ங்க ஓகேங்க ரிட்டர்ன் நல்லது
பா மா அனுப்பு போட்டுடு பண்ணு கொடுங்க குடுங்க வாங்க ऐसा ऐसे वैसा ही आना आइए आइएगा जाना ठीक
""".split())


def consents(t: str) -> bool:
    """For a message with a yes-word: False when the yes is negated, doubted, asked about or conditional."""
    return not (NOT_CONSENT.search(t) or UNDECIDED.search(t))


# "Cancel kar do" alone could mean "cancel this request". Naming the action confirms it only after a real yes.
_ACTION_WORD = _any(r"\b(?:return|cancel|back|send|take|online|upi|link|switch|share|wapas|bhej\w*|le\s+jao|done|now|karna|karwa\w*)\b", r"रद्द|वापस|भेज|कैंसल|लिंक|लौटा|ऑनलाइन", r"(?<![\u0B80-\u0BFF])ரத்து|திருப்பி|அனுப்பு|அனுப்பி|கேன்சல்|லிங்க்|கொண்டு|வாங்க")
_OPENS_WITH_YES = _any(r"^\W*ha\b(?!\W*ha)", r"^\W*(?:yes|yeah|yep|yup|ok|okay|okk|sure|correct|confirm|confirmed|please\s+(?:proceed|confirm)|go\s+ahead|sounds\s+good|perfect|great|fine|alright|agreed|absolutely|definitely|certainly|of\s+course|yup|haanji|hanji|zaroor|chalega|haan|haa|han|ji|theek|thik|bilkul)\b",
                       r"^\W*(?:हाँ|हां|जी|ठीक|बिल्कुल|ओके|ज़रूर|जरूर|अवश्य|मंजूर|मंज़ूर)(?=[\s,.!]|$)", r"^\W*(?:ஆம்|ஆமாம்|ஆமா|ஆமாங்க|சரி|சரிங்க|ஓகே|ஓகேங்க|கண்டிப்பா|கண்டிப்பாக|நிச்சயமா|நிச்சயமாக|சரிதான்)(?=[\s,.!]|$)")
_NOT_A_YES = _any(
    r"^\W*(?:is|are|was|does|did|has|have|can|could|will|would|kya|kaun|kab)\b|^\W*(?:क्या|कौन|कब)(?=\s)",  # a question without its mark
    r"^\W*(?:ha+\W+)+ha+\W*$",  # laughter
    r"\bji\s+na\b|^\W*na\b",  # "ji na" is a polite no
    r"\b(?:right|correct|sahi)\s+(?:parcel|order|delivery|link)\b", r"(?:👎|❌|🚫|✋|🤔|😡|🤬|😠|🙄|🤷)",
    r"\b(?:i|we)(?:\s+(?:would\s+like\s+to|want\s+to|must|have\s+to)|\'ll|\'d)?\s+(?:take|took|taking)\s+(?:that|it|my\s+\w+|this)\s+back\b|\btake\s+(?:that|my\s+(?:yes|words?))\s+back\b|\b(?:changed|changing)\s+my\s+mind\s+again\b|\bon\s+second\s+thoughts?\b",
)


def explicit_consent(t: str) -> bool:
    """True only when the whole message is an agreement. "Yes, but not that one", "haan bol raha hoon ruko" and
    anything else with words left over is not enough to write to the TMS; the agent asks again."""
    t = _NO_WORRIES.sub(" ", t)
    if re.search("[?？؟]", t) or not consents(t) or _NEGATED.search(t) or _NOT_A_YES.search(t):
        return False
    if _ACTION_WORD.search(t) and not _OPENS_WITH_YES.search(t):
        return False
    for remark in (AT_HOME, _THAT_DAY, _ONLY_CANCEL, _HAVE_ONE):
        t = remark.sub(" ", t)
    words = re.findall(r"[^\s,.!;:।\-\"()]+", t)
    return all(w in _CONSENT_WORDS or not re.search(r"[a-z0-9\u0900-\u097F\u0B80-\u0BFF]", w) for w in words)


def refuses_consent(t: str) -> bool:
    """Wordings that contain a yes-word and are none: "ji na", "correct order", laughter, a question."""
    return bool(_NOT_A_YES.search(t))


def only_agreement(rest: str) -> bool:
    """What is left of a clear yes after its supporting remarks: agreement words, or nothing."""
    if not consents(rest) or _NEGATED.search(rest) or re.search(r"👎|❌|🚫|✋|🤔|😡|🤬|😠|🙄|🤷", rest):
        return False
    words = re.findall(r"[^\s,.!;:।\-\"()]+", rest)
    return all(w in _CONSENT_WORDS or not re.search(r"[a-z0-9\u0900-\u097F\u0B80-\u0BFF]", w) for w in words)


def agrees(t: str) -> bool:
    return bool(AGREES.search(t)) and not _NEGATED.search(_NO_WORRIES.sub(" ", t))


# ------------------------------------------------- the day: "not today", "some other day", and "the second one"
NOT_TODAY = _any(
    r"\bnot\s+(?:for\s+)?today\b", r"\b(?:don't|do\s+not|can't|cannot)\s+(?:come|deliver|send|bring)?\s*(?:it\s+)?today\b",
    r"\baaj\s+(?:nahi|mat)\b(?!\s+(?:tha|thi|the|aaya|mila))", r"आज\s+(?:नहीं|मत)(?!\s+(?:था|थी|थे|आया|मिला))",
    r"(?:இன்று|இன்னைக்கு|இன்னிக்கு)\s+(?:வேண்டாம்|வேணாம்|முடியாது)",
)
OTHER_DAY = _any(
    r"\b(?:another|some\s+other|any\s+other|a\s+different)\s+(?:day|date|time)\b", r"\b(?:reschedule|postpone)\b",
    r"\b(?:come|deliver|bring|send)\s+(?:it\s+)?(?:back\s+)?later\b",
    r"\b(?:kisi\s+(?:aur|dusre|doosre)|dusre|doosre)\s+(?:din|time)\b", r"\bbaad\s+(?:mein|me)\s+(?:aa|bhej|la|deliver|de\b)",
    r"(?:किसी\s+(?:और|दूसरे)|दूसरे)\s+दिन", r"बाद\s+में\s+(?:आ|भेज|ला|दे)", r"(?:வேறு|வேற|இன்னொரு)\s+நாள",
)
_CANT_WAIT = re.compile(r"\b(?:wait|waiting)\s+(?:for\s+)?another\b")
_PICK_END = r"(?:\s+(?:please|pls|plz|is|better|good|fine|ok|okay|hai|theek|thik|sahi|rahega|works|for|me))*\W*$"
FIRST = _any(r"^\W*(?:the\s+)?(?:first|1st|former)(?:\s+(?:one|option))?" + _PICK_END, r"^\W*(?:option\s+)?(?:1|one)\W*$",
             r"^\W*(?:pehla|pehle|pahla)(?:\s+(?:wala|wali|option))?" + _PICK_END, r"^\W*पहल[ाे](?:\s+(?:वाला|वाले|विकल्प))?(?:\s+(?:तरीका|ऑप्शन|ठीक|सही|अच्छा|बेहतर|लगा|है|रहेगा))*\W*$",
             r"^\W*முதல்(?:ாவது)?(?:\s*\S+)?\W*$", r"^\W*முதல்ல\s+சொன்னது\W*$")
SECOND = _any(r"^\W*(?:the\s+)?(?:second|2nd|latter)(?:\s+(?:one|option))?" + _PICK_END, r"^\W*(?:option\s+)?(?:2|two)\W*$",
              r"^\W*(?:dusra|doosra|dusri|doosri)(?:\s+(?:wala|wali|option))?" + _PICK_END, r"^\W*दूसर[ाे](?:\s+(?:वाला|वाले|विकल्प))?(?:\s+(?:तरीका|ऑप्शन|ठीक|सही|अच्छा|बेहतर|लगा|है|रहेगा))*\W*$",
              r"^\W*(?:இரண்டாவது|ரெண்டாவது)(?:\s*\S+)?\W*$", r"^\W*(?:இரண்டாவது|ரெண்டாவது)\s+தான்\s+(?:வசதி|நல்லது|சரி|ஓகே|வேணும்)\W*$")


# "Good morning" greets; it does not choose the morning slot. "Saturday is good, morning" does.
GREETING = _any(r"(?<!is )(?<!be )(?<!are )(?<!very )\bgood\s+(?:morning|afternoon|evening|night)\b(?!\s+slot)", r"\bshubh\s+(?:prabhat|sandhya|ratri)\b|शुभ\s+(?:प्रभात|संध्या|रात्रि)",
                r"(?:காலை|மதிய|மாலை|இரவு)\s+வணக்கம்")


def without_greeting(t: str) -> str:
    return GREETING.sub(" ", t)


def other_day(t: str) -> bool:
    return bool(OTHER_DAY.search(t)) and not _CANT_WAIT.search(t)


def picks(t: str) -> int | None:
    """Which of two offered options a short reply points to. Only meaningful right after an offer."""
    return 1 if FIRST.search(t) else 2 if SECOND.search(t) else None


def keeps_order(t: str) -> bool:
    return bool(KEEP_ORDER.search(t))


def wants_it(t: str) -> bool:
    return bool(WANTS_IT.search(t))


def not_ordered(t: str) -> bool:
    return bool(NOT_ORDERED.search(t) or IDENTITY_MISUSED.search(t) or SOMEONE_ELSES.search(t))


def not_needed(t: str) -> bool:
    return bool(NO_LONGER_NEEDED.search(t))


def stop_messages(t: str) -> bool:
    return bool(STOP_MESSAGES.search(t))


def cannot_pay(t: str) -> bool:
    """No money, or not able to pay now (without saying how they would rather pay)."""
    return bool(NO_CASH.search(t) or CANNOT_PAY.search(t) or AWAITING_INCOME.search(t) or TIGHT_MONEY.search(t))


def wants_online(t: str) -> bool:
    """False when the payment words in the message are negated: 'I can't pay online', 'भुगतान नहीं कर सकता'."""
    if NOT_ONLINE.search(t):
        return False
    return not (CANNOT_PAY.search(t) and not ONLINE_WORD.search(t))


def declines_to_talk(t: str) -> bool:
    return bool(NO_TALK.search(t)) and not NOT_A_BOT.search(t)


def asks_for_human(t: str) -> bool:
    if NOT_A_BOT.search(t):
        return True
    return bool(HUMAN_REQUEST.search(t) or CONTACT_REQUEST.search(t)) and not declines_to_talk(t)


def off_topic_question(t: str) -> bool:
    """A question about another subject. Rain as a reason ('it is raining, come tomorrow') is about the delivery."""
    if not _QUESTION.search(t) or _ABOUT_DELIVERY.search(t) or _BUSY_WITH.search(t):
        return False
    return bool(_TOPIC.search(t) or _OTHER_REQUEST.search(t) or GENERAL_QUESTION.search(t) or (HOW_TO_MAKE.search(t) and not _OUR_BUSINESS.search(t)))
