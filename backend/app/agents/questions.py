"""Questions customers often ask instead of answering ours. The answer uses only what the shipment record says.

Looked at only when the rules found no intent, so a wish, a refusal or a STOP in the same message always comes first.
Nothing here can confirm or write anything.
"""
from __future__ import annotations

import re

_COURIER = r"(?:nobody|no\s*one|courier|rider|delivery\s+(?:boy|guy|man|person|agent|wal[ae]|partner)|he|they|you(?:\s+(?:people|guys))?)"
_PARCEL = r"(?:parcel|order|package|packet|shipment|delivery|product|item|saam?an)"
_KEEPER = r"(?:security|guard|watchm[ae]n|chow?kidar|neighbou?rs?|padosi|reception|front\s+desk)"

_OTHER_THING = re.compile(r"\b(?:call|message|msg|sms|link|otp|mail|email|cash|money|refund|paise|paisa|salary|address|reply|update|confirmation|details|number)\b|मैसेज|कॉल|लिंक|पैसे|पैसा|மெசேஜ்|கால்|லிங்க்|பணம்")
_NOT = re.compile(r"\b(?:not|never|no|n't|nahi|nahin|nhi|yet)\b|n't\b|नहीं|இல்லை|இல்ல|வரல|கிடைக்கல")

RECEIVED = re.compile(
    r"\b(?:already|have|just|was|been|has)\s+(?:\w+\s+)?(?:received|delivered|collected)\b|\balready\s+got\b"
    r"|^\W*(?:i\s+)?(?:received\s+(?:it|my|the)|got\s+(?:my|the))\b"  # "got it" alone means "understood"
    r"|\bmil\s+(?:gaya|gya|chuka|gayi)\b|मिल\s+(?:गया|गई|चुका)|கிடைச்சிடுச்சு|கிடைச்சாச்சு|கிடைத்துவிட்டது|வாங்கிட்டேன்|வந்துடுச்சு|வந்துவிட்டது")
NEVER_CAME = re.compile(
    rf"\bfake\s+(?:attempt|delivery|update|remark)|\b(?:nobody|no\s*one)\s+(?:\w+\s+)?(?:came|come|called|visited|showed|turned)\b"
    rf"|\b{_COURIER}\s+(?:\w+\s+){{0,2}}?(?:never|did\s+not|didn't|has\s+not|hasn't|have\s+not|haven't)\s+(?:even\s+|ever\s+)?(?:c[ao]me|turn(?:ed)?\s+up|show(?:ed)?\s+up|visit(?:ed)?|ring|rang|call(?:ed)?)\b"
    r"|\b(?:koi|courier|rider|delivery\s*(?:boy|wal[ae])|wo|woh)\b[^.!?]*\b(?:aa?y[ae]\s+(?:hi\s+)?(?:nahi|nahin|nhi)|(?:nahi|nahin|nhi)\s+aa?y[ae])\b"
    r"|(?:कोई|कूरियर|डिलीवरी|राइडर|लड़का)[^.!?।]*(?:(?:आया|आए|आये)\s+(?:ही\s+)?नहीं|नहीं\s+(?:आया|आए|आये))"
    r"|(?:யாரும்|யாருமே|கூரியர்|டெலிவரி|ஆள்)[^.!?]*(?:வரவில்லை|வரவே\s*இல்ல|வரல)")
SOMEONE_ELSE = re.compile(
    rf"\b(?:leave|give|hand|drop|keep|deliver)\b[^.!?]*\b{_KEEPER}\b|\b{_KEEPER}\b[^.!?]*\b(?:de\s+(?:do|dena|dijiye|de)|rakh\w*|ch+od\w*|chh?od\w*)\b"
    r"|(?:गार्ड|चौकीदार|सिक्योरिटी|वॉचमैन|पड़ोसी|पड़ोस)[^.!?।]*(?:दे\s|दे$|दीजिए|छोड़|रख)"
    r"|(?:செக்யூரிட்டி|வாட்ச்மேன்|காவலாளி|பக்கத்து\s*வீட்ட)[^.!?]*(?:கொடு|குடு|விட்டு|வச்சு|வைத்து)")
AMOUNT = re.compile(
    r"\bhow\s+much\b(?!\s+(?:time|longer|more\s+time))[^.!]*\b(?:pay|cash|amount|money|cost|give|total|ready|cod|keep)\b|\bhow\s+much\s+is\s+(?:it|the|my)\b"
    r"|\b(?:what(?:'s|\s+is)|tell\s+me)\s+(?:the\s+|my\s+)?(?:total\s+|cod\s+)?(?:amount|total|price|bill)\b"
    r"|\bkitn[aei]\s+(?:paisa|paise|cash|amount|rupay[ae]|rupees|dena|dene|pay|ka\s+hai)\b|(?:कितना|कितने|कितनी)\s+(?:पैसा|पैसे|रुपये|रुपए|कैश|नकद|भुगतान|देना|देने|रकम|राशि)"
    r"|எவ்வளவு\s+(?:பணம்|ரூபாய்|காசு|கொடுக்க|குடுக்க|செலுத்த|தர|கட்ட)|(?:பணம்|தொகை|காசு)\s+எவ்வளவு")
WHERE = re.compile(
    rf"\bwhere(?:'s|\s+is|\s+has)?\b[^.!]*\b{_PARCEL}\b|\b(?:status|track(?:ing)?)\b[^.!]*\b{_PARCEL}\b|\b{_PARCEL}\b[^.!]*\b(?:status|tracking)\b"
    rf"|\b{_PARCEL}\b[^.!]*\b(?:kahan?|kidhar)\b|\b(?:kahan?|kidhar)\b[^.!]*\b{_PARCEL}\b|\b(?:not|never|haven't|didn't)\s+(?:yet\s+)?(?:received|got|get|receive)\b[^.!]*\b(?:{_PARCEL}|it|yet)\b"
    r"|(?:पार्सल|ऑर्डर|सामान|डिलीवरी|पैकेट)[^.!।]*(?:कहाँ|कहां|किधर)|(?:कहाँ|कहां|किधर)[^.!।]*(?:पार्सल|ऑर्डर|सामान|पैकेट)"
    r"|(?:பார்சல்|ஆர்டர்|பொருள்|பேக்கேஜ்)[^.!]*எங்க|எங்க[^.!]*(?:பார்சல்|ஆர்டர்|பொருள்)")


def asked(text: str) -> str | None:
    """received | never_came | someone_else | amount | where, or None."""
    t = (text or "").lower().replace("’", "'")
    if RECEIVED.search(t) and "?" not in t and not _NOT.search(t) and not _OTHER_THING.search(t):
        return "received"
    for name, pattern in (("never_came", NEVER_CAME), ("someone_else", SOMEONE_ELSE), ("amount", AMOUNT), ("where", WHERE)):
        if pattern.search(t):
            return name
    return None
