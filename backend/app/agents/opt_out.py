"""More ways to say "stop messaging me", in four languages.

An opt-out is permanent, and a missed one keeps messaging somebody who said no. So the wording is read widely, but it has to
be about the messages, the number, the list or the contact itself. A delivery that should wait ("don't send it today"), a
changed number ("remove my old number, use this one") or a wish for messages instead of calls is no opt-out.
"""
from __future__ import annotations

import re

from app.agents.intent_patterns import _any, gap

_MSG = r"(?:messages?|msgs?|texts?|sms|whatsapps?|notifications?|updates?|reminders?)"
_MSG_HI = r"(?:मैसेज|मेसेज|मैसेजेस|संदेश|एसएमएस|नोटिफिकेशन|अपडेट)"
_MSG_TA = r"(?:மெசேஜ|மெஸேஜ|செய்தி|எஸ்எம்எஸ்|நோட்டிபிகேஷன்|அப்டேட்)"
_LIST = r"(?:list|system|records?|database|contacts?|group)"
_LIST_HI = r"(?:लिस्ट|सूची|सिस्टम|रिकॉर्ड|डेटाबेस|ग्रुप)"
_LIST_TA = r"(?:லிஸ்ட்|பட்டியல்|சிஸ்டம்|குரூப்)"
_REMOVE = r"(?:hata|nikaal|nikal|delete|remove|mita)"
_REMOVE_HI = r"(?:हटा|निकाल|डिलीट|रिमूव|मिटा)"
_REMOVE_TA = r"(?:நீக்க|நீக்கி|எடுத்து|எடுங்க|டெலீட்|ரிமூவ்|தூக்கி)"
_LATER = r"(?!\s+(?:before|after|until|till|on|at|in|when|while|during|if|unless|between|today|now|tomorrow|so\s+early|so\s+late|late|early))"

# STOP on its own, also as people write it in Hindi and Tamil script, with a courtesy at most
_ALONE = re.compile(
    r"^\W*(?:(?:please|pls|plz|प्लीज़?|ப்ளீஸ்)\W+)?(?:stop|unsubscribe|opt[\s-]?out|स्टॉप|स्टाप|अनसब्सक्राइब|ஸ்டாப்|அன்சப்ஸ்கிரைப்)"
    r"(?:\W+(?:stop|स्टॉप|ஸ்டாப்|all|now|please|pls|plz|kar\s*(?:o|do|dijiye)|करो|कर\s+दो|कीजिए|प्लीज़?|பண்ணுங்க|ப்ளீஸ்|thanks|thank\s+you))*\W*$", re.I)

# The same with small words around it: "Hi, STOP", "ok stop", "thanks, stop", "bhai stop karo". Every word of the message has to be
# one of these, so "stop, I will keep the parcel" and "stop at the gate" are not meant. "रुको" and "ruko" (wait) are not STOP; "रुको, STOP" is.
_HELLO = (r"(?:hi+|hello|helo|hey|hlo|dear|sir|madam|ma'am|bro|brother|bhai|bhaiya|yaar|ji|team|namaste|vanakkam|anna|thanks|thank\s+you|thanx|thx|sorry|please|pls|plz|kindly|just|now|"
          r"नमस्ते|हेलो|हैलो|भाई|भैया|सर|मैडम|जी|यार|धन्यवाद|शुक्रिया|कृपया|प्लीज़?|बस|अब|வணக்கம்|ஹலோ|சார்|மேடம்|அண்ணா|நன்றி|தயவுசெய்து|ப்ளீஸ்)")
_YES_NO = r"(?:ok+|okay|okey|k|yes|yeah|ya|no+|nope|nah|haan?|nahi|nahin|theek\s+hai|thik\s+hai|enough|हाँ|हां|नहीं|ठीक\s+है|ओके|சரி|ஓகே|ஆமா|ஆமாம்|இல்ல|இல்லை|வேண்டாம்|போதும்)"
_WAIT = r"(?:wait|ruko|rukiye|रुको|रुकिए|रुकिये)"
_STOP_WORD = r"(?:stopp*|unsubscribe|opt[\s-]?out|स्टॉप|स्टाप|ஸ்டாப்)"
_STOP_TAIL = (r"(?:it|this|that|all|everything|now|already|immediately|kar\s*(?:o|do|dijiye|dena)|kijiye|karna|pannunga|pannu|i\s+said|करो|कर\s+दो|कीजिए|करें|பண்ணுங்க|பண்ணு|பண்ணுங்கள்)")
# "haan band karo" may answer "shall we cancel?", so a yes or no in front counts only with the word STOP itself
_ENOUGH = r"(?:(?:bas|band|bandh)\s+kar(?:o|\s*do|iye|\s+dijiye)|(?:बस|बंद)\s+(?:करो|करें|कीजिए|कर\s+दो|कर\s+दीजिए)|niru(?:th|tt|tth|thth)u(?:nga|ngal)?|நிறுத்து(?:ங்கள்|ங்க)?)"
# No calls and nothing else said, no time and no wish for messages instead: the customer wants no contact
_NO_CALLS = (r"(?:(?:stop|quit)\s+(?:calling|phoning|ringing)(?:\s+(?:me|us|here|this\s+number))?|(?:don't|dont|do\s+not|never)\s+(?:ever\s+)?(?:call|phone|ring)(?:\s+(?:me|us|here|this\s+number))?"
             r"|(?:mujhe\s+|mujhko\s+)?(?:call|phone|fone)\s+(?:mat|na)\s+kar(?:o|na|iye|iyega|ein)|(?:call|phone|fone)\s+kar(?:na|ne)\s+(?:band|bandh)\s+kar(?:o|\s*do|iye|\s+dijiye)"
             r"|(?:मुझे\s+)?(?:कॉल|काल|फ़ोन|फोन)\s+(?:मत|न|ना)\s+(?:करो|करना|कीजिए|कीजिएगा|करिए|करें)|(?:कॉल|काल|फ़ोन|फोन)\s+करना\s+बंद\s+(?:करो|करें|कीजिए|कर\s+दो|कर\s+दीजिए)"
             r"|(?:enakku\s+|enna\s+)?(?:call|phone)\s+pann\w*(?:theenga|dheenga|thinga|dhinga|tinga|dinga|theenge|atha|adha|adhe|athe)"
             r"|(?:எனக்கு\s+|என்னை\s+)?(?:கால்|ஃபோன்|போன்)\s+(?:பண்ணாதீங்க|பண்ணாதீர்கள்|பண்ணாதே|பண்ணாத|செய்யாதீங்க|செய்யாதீர்கள்|பண்ண\s+வேண்டாம்|செய்ய\s+வேண்டாம்))")
_AGAIN = r"(?:again|any\s*more|ever|at\s+all|dobara|phir\s+se|ab|aage\s+se|दोबारा|फिर\s+से|अब|आगे\s+से|இனி|இனிமே|இனிமேல்|திரும்ப|மறுபடி|மறுபடியும்)"
_LETTER = r"[\w\u0900-\u097F\u0B80-\u0BFF]"  # a vowel sign is no \w, but it is part of its word


def _words(meant: str, around: str) -> re.Pattern:
    return re.compile(rf"(?<!{_LETTER})(?:(?P<meant>{meant})|{around})(?!{_LETTER})", re.I)


_WITH_SMALL_WORDS = (_words(_STOP_WORD, f"{_HELLO}|{_YES_NO}|{_WAIT}|{_STOP_TAIL}"), _words(_ENOUGH, _HELLO),
                     _words(_NO_CALLS, f"(?!now(?!{_LETTER}))(?:{_HELLO}|{_YES_NO}|{_AGAIN})"))


def _only_says_stop(raw: str) -> bool:
    """Take the known words out in one pass (no nested repeats: a long message must not cost more than its length).
    Nothing may be left, and one of the words has to be the stop itself."""
    text = raw.replace("\u2019", "'")
    for words in _WITH_SMALL_WORDS:
        found = False

        def drop(m: re.Match) -> str:
            nonlocal found
            found = found or m["meant"] is not None
            return " "
        if not re.search(_LETTER, words.sub(drop, text)) and found:
            return True
    return False


_LEAVES = _any(
    # ---- English
    r"\bopt(?:ing)?\s+(?:me|us|this\s+number)\s+out\b|\b(?:i\s+(?:am|want\s+to|wish\s+to|would\s+like\s+to)|i'm|i'd\s+like\s+to)\s+(?:be\s+)?opt(?:ing|ed)?[\s-]*out\b",
    r"\b(?:remove|delete|take|drop|strike|block)\s+(?:me|us|my\s+(?:name|details|contact))\s+(?:off|from|out\s+of)\s+(?:this|these|that|your|the|any|all|here)\b",
    r"\b(?:don't|do\s+not|never)\s+(?:ever\s+)?(?:message|text|contact|msg|ping|whatsapp|write\s+to)\s+(?:me|us|(?:to\s+|on\s+)?(?:this|my)\s+number|here)\b" + _LATER,
    r"\b(?:don't|do\s+not|never)\s+(?:ever\s+)?send\s+(?:me\s+|us\s+)?(?:any\s*thing|any\s+of\s+(?:this|these))(?:\s+(?:else|more|again|any\s*more|ever))+\s*(?=[.,!]|$)",
    r"\b(?:cancel|end|cease|halt|quit|discontinue|cut|kill|mute|turn\s+off|switch\s+off|enough\s+(?:of|with))\s+(?:all\s+)?(?:the\s+|these\s+|those\s+|this\s+|your\s+|such\s+|my\s+|all\s+)*" + _MSG + r"\b(?!\s+(?:to|of|on|for|about|my)\b)",
    r"\b(?:stop|quit)\s+(?:spamming|bothering|disturbing|pinging|contacting|harassing|troubling|whatsapping|pestering)\b",
    r"\b(?:do\s+not|don't|no\s+longer)\s+(?:want|wish|like)\s+(?:to\s+be\s+(?:contacted|messaged|texted)|you\s+(?:to\s+)?(?:contact|messag|text)\w*)\b",
    # ---- Hindi in Latin letters
    r"\b" + _LIST + r"\s+(?:se|mein\s+se|me\s+se)\s+" + gap(3) + _REMOVE + r"\w*|\b(?:mera|mere|hamara)\s+(?:naam|contact)\s+" + gap(4) + _REMOVE + r"\w*",
    r"\b(?:number|contact)\s+(?:hi\s+)?" + _REMOVE + r"\w*\s+(?:kar\s*)?(?:do|dijiye|dena|de|dijiyega)?\s*(?:mera|hamara)\b",
    r"\b(?:mujhse|mujhe|humse|mere\s*se|is\s+number\s+(?:par|pe))\s+" + gap(2) + r"(?:contact|sampark)\s+(?:mat|na)\s+kar",
    r"\b(?:contact|sampark|spam|messages?|msgs?)\s+(?:kar|bhej)(?:na|ne)\s+(?:ab\s+)?(?:band|bandh|chhod|chod)\b",
    r"\b(?:is|mere)\s+number\s+(?:par|pe)\s+" + gap(3) + r"(?:mat|na)\s+(?:bhej|kar)\w*(?=\W*$)",
    # ---- Hindi
    _LIST_HI + r"\s+(?:से|में\s+से)\s+" + gap(3) + _REMOVE_HI + r"|(?:मेरा|हमारा)\s+(?:नाम|कॉन्टैक्ट)\s+" + gap(4) + _REMOVE_HI,
    r"(?:नंबर|नम्बर)\s+" + _REMOVE_HI + r"\S*\s+(?:कर\s*)?(?:दो|दीजिए|देना)?\s*(?:मेरा|हमारा)",
    r"(?:मुझसे|मुझे|हमसे|इस\s+नंबर\s+पर)\s+" + gap(2) + r"(?:संपर्क|सम्पर्क|कॉन्टैक्ट)\s+(?:मत|न|ना)\s+कर",
    r"(?:संपर्क|सम्पर्क|कॉन्टैक्ट)\s+कर(?:ना|ने)\s+(?:अब\s+)?(?:बंद|छोड़)",
    r"(?:अब\s+(?:और\s+)?|आगे\s+से\s+|और\s+)(?:कोई\s+)?" + _MSG_HI + r"\S*\s+" + gap(1) + r"(?:नहीं|मत|न|ना)(?=\s|$)",
    # ---- Tamil
    _LIST_TA + r"\S*\s+" + gap(4) + _REMOVE_TA + r"|(?:என்|என்னோட|எங்க)\s+(?:பேர|பெயர)\S*\s+" + gap(3) + _REMOVE_TA,
    r"(?:என்|என்னோட|எங்க|இந்த)\s+(?:நம்பர|எண்ண|நம்பரை)\S*\s+" + gap(2) + _REMOVE_TA,
    r"(?:காண்டாக்ட்|காண்டாக்|தொடர்பு)\s+(?:பண்ணாத|கொள்ளாத|செய்யாத|பண்ண\s+வேண்டாம்|செய்ய\s+வேண்டாம்)",
    _MSG_TA + r"\S*\s+" + gap(3) + r"(?:நிறுத்|ஸ்டாப்|நிப்பாட்ட)|" + _MSG_TA + r"\S*\s+(?:எதுவும்|எல்லாம்|ஏதும்)\s+(?:வேண்டாம்|வேணாம்)",
    # ---- Tamil in Latin letters
    r"\b(?:message|messages|msg|msgs|sms)\s+(?:(?:ini|inimel|inime|enakku|ellam)\s+)?(?:anu+pp?|pann|pan|pod|sei)\w*(?:theenga|dheenga|thinga|dhinga|tinga|dinga|theenge|atha|adha|adhe|athe)\b",
    r"\b(?:message|messages|msg|msgs|sms)\s+(?:ellam\s+)?(?:venda|vendam|venaam|venam)\b|\b(?:tholla|thollai|thontharavu|thondharavu|disturb)\s+(?:pann|kudukk|seyy)\w*(?:theenga|dheenga|thinga|dhinga|atha|adha)\b",
)

# "don't bother me" ends the messages when it is all they say; after an insult it is anger, and the chat closes politely
_BOTHERED = _any(
    r"\b(?:don't|do\s+not|never)\s+(?:ever\s+)?(?:bother|disturb|pester|spam|trouble)\s+(?:me|us)\b" + _LATER,
    r"\b(?:mujhe|mujhko|mereko|hume|humein|hamein)\s+" + gap(2) + r"(?:pareshan|disturb|tang|spam)\s+(?:mat|na|karna\s+(?:band|bandh))\b",
    r"(?:मुझे|मुझको|हमें)\s+" + gap(2) + r"(?:परेशान|डिस्टर्ब|तंग)\s+(?:मत|न|ना|करना\s+(?:बंद|छोड़))",
    r"(?:தொந்தரவு|தொல்லை|டிஸ்டர்ப்)\s+(?:பண்ணாத|செய்யாத|கொடுக்காத|குடுக்காத|தராத|பண்ண\s+வேண்டாம்|செய்ய\s+வேண்டாம்|பண்ணுறத\S*\s+நிறுத்த)",
)

_SMALL_WORDS = frozenset("""please pls plz kindly just now again any more anymore ever with this these ok you guys people bhai yaar aap log ab aage se phir dobara karo kijiye
kariye karein kar do dijiye अब आगे से फिर दोबारा करो कीजिए करें कर दो प्लीज़ प्लीज இனி இனிமே இனிமேல் என்னை எனக்கு ப்ளீஸ் திரும்ப மறுபடி""".split())

_OTHER_NUMBER = _any(  # the number changes, the messages go on
    r"\b(?:old|purana|purane|wrong|galat|second|other|dusra|doosra|new|naya|instead|alternate|another)\b", r"\b(?:use|call|try)\s+(?:on\s+)?(?:this|my|the)\s+(?:\w+\s+)?(?:number|one)\b",
    r"पुराना|पुराने|गलत|ग़लत|दूसरा|दूसरे|नया|नए", r"பழைய|தப்பான|தவறான|வேற|புது|புதிய")
_MESSAGES_WELCOME = _any(  # "don't call, message me": messages are what they want
    r"\b(?:just|only|sirf|bas|instead|rather)\s+" + gap(1) + r"(?:message|text|msg|whatsapp|sms)\b", r"\b(?:message|text|msg|whatsapp)\s+(?:me\s+)?(?:instead|only)\b",
    r"\b(?:message|msg|whatsapp)\s+(?:kar|bhej)\s*(?:o|do|dena|dijiye)\b(?!\s+(?:band|bandh|mat))", r"(?:मैसेज|मेसेज)\s+(?:करो|कर\s+दो|कर\s+देना|कीजिए|भेजो|भेज\s+दो)(?!\s+(?:बंद|मत))", r"(?:மெசேஜ்|மெஸேஜ்)\s+(?:பண்ணுங்க|அனுப்புங்க|போடுங்க)")


def leaves(raw: str, t: str) -> bool:
    """Does the customer end the messages for good? `raw` is the text as sent, `t` the standardised one."""
    if _ALONE.match(raw) or _only_says_stop(raw):
        return True
    if not (_LEAVES.search(t) or _LEAVES.search(raw.lower())):
        m = _BOTHERED.search(t)
        if not m:
            return False
        said = t[:m.start()] + " " + re.sub(r"^\S+", "", t[m.end():])
        if any(w not in _SMALL_WORDS for w in re.findall(r"[^\s,.!;:।\-]+", said)):
            return False
    return not (_OTHER_NUMBER.search(t) or _MESSAGES_WELCOME.search(t))
