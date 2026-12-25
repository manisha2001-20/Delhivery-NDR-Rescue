"""Everyday answers the older rules missed: being in on a day, being away on a day, another address, a bare "stop".

Being away never books anything: "I am not available tomorrow" names the one day that does not work.
"""
from __future__ import annotations

import re

from app.agents.intent_patterns import _any

_DAY = (r"(?:(?:on\s+)?(?:day\s+after\s+tomorrow|tomorrow|today|(?:mon|tues|wednes|thurs|fri|satur|sun)day)|kal|parso|aaj|(?:som|mangal|budh|guru|shukra|shani|ravi)[vw]ar"
        r"|कल|परसों|आज|(?:सोम|मंगल|बुध|गुरु|शुक्र|शनि|रवि)वार|(?:நாளை\s*மறுநாள்|நாளை|இன்னைக்கு|இன்று|மறுநாள்|திங்கள்|செவ்வாய்|புதன்|வியாழன்|வெள்ளி|சனி)(?:க்கிழமை)?(?:க்கு)?)")
_PART = r"(?:subah|dopahar|shaam|सुबह|दोपहर|शाम|காலை|காலையில்|மதியம்|மாலை|மாலையில்|சாயங்காலம்)(?:\s+(?:ko|mein|को|में))?"
_ME = r"(?:main|mai|hum|मैं|हम|நான்|நாங்க|நாங்கள்)"
_IN = r"(?:available|free|(?:at\s+)?home|around|in|there)"
_IN_HI = r"(?:available|free|ghar\s+(?:pe|par|mein)|उपलब्ध|अवेलेबल|फ्री|घर\s+(?:पर|पे|में))"

# the day itself is ruled out. Within one clause, so "not tomorrow, come on Friday" keeps Friday
_AWAY = _any(
    r"\b(?:i|we|nobody|no\s*one)(?:'m|'re|\s+am|\s+are|\s+is)?\s*(?:won't|\s*will\s+not|\s*not|\s*can't|\s*cannot|\s*will|\s*is)?\s*(?:going\s+to\s+)?(?:be\s+)?" + _IN + r"\s+" + _DAY,
    _DAY + r"\s+(?:(?:i|we)(?:'m|'re|\s+am|\s+are)?\s*(?:won't|\s*will\s+not|\s*not)\s*(?:be\s+)?" + _IN + r")\b",
    _DAY + r"\s+(?:" + _ME + r"\s+)?(?:to\s+|तो\s+)?" + _IN_HI + r"\s+(?:nahi|नहीं)(?:\s+(?:hu|hoon|hun|hain|hai|rahunga|rahungi|rahenge|hunga|hungi|honge|milunga|milungi|हूँ|हूं|हैं|है|रहूँगा|रहूंगा|रहूँगी|रहूंगी|रहेंगे|मिलूँगा|मिलूंगा))?(?=[\s,.!।]|$)",
    _DAY + r"\s+(?:" + _ME + r"\s+)?(?:வீட்(?:டில்|டுல|ல)\s+)?(?:இருக்க\s+மாட்டேன்|இருக்க\s+மாட்டோம்|இருக்கமாட்டேன்|இல்ல(?:ை|)(?=[\s,.!]|$))",
)
_NEGATED = re.compile(r"\b(?:won't|not|can't|cannot|nobody|no\s*one|nahi)\b|नहीं|மாட்ட|இல்ல")

# the whole message (apart from a courtesy) says when they are in; "tomorrow I will be in the office" is not that
IN_THAT_DAY = _any(
    r"^\W*(?:(?:haan|ji|हाँ|हां|जी)\W+)?(?:" + _ME + r"\s+)?" + _DAY + r"\s+(?:" + _PART + r"\s+)?(?:" + _ME + r"\s+)?(?:उपलब्ध|अवेलेबल|फ्री)?\s*(?:हूँ|हूं|हैं|रहूँगा|रहूंगा|रहूँगी|रहूंगी|रहेंगे)\s*[.!।]*\s*$",
    r"^\W*(?:(?:ஆமா|ஆமாம்|சரி)\W+)?(?:" + _ME + r"\s+)?" + _DAY + r"\s+(?:" + _PART + r"\s+)?(?:" + _ME + r"\s+)?(?:இருப்பேன்|இருப்போம்|இருக்கிறேன்|இருக்கேன்|இருக்கோம்)\s*[.!]*\s*$",
)

OTHER_ADDRESS = re.compile(
    r"\b(?:dusr[ei]|doosr[ei]|alag|naye|nayi)\s+(?:address|pate|jagah)\b(?!\s+(?:\w+\s+)?(?:mat|na|nahi)\b)"
    r"|(?:दूसरे|दूसरी|अलग|नए|नये|नई)\s+(?:पते|एड्रेस|जगह)(?!\s+(?:\S+\s+)?(?:मत|न|ना|नहीं)(?=\s|$))")

# "stop" and nothing else, in words the opening message does not offer. "रुको" (wait) and "रोको" (hold the parcel) are not this
STOP_ALONE = re.compile(
    r"^\W*(?:(?:please|कृपया|प्लीज़?|தயவுசெய்து|ப்ளீஸ்)\W+)?(?:band\s+kar(?:o|\s+do|\s+dijiye)|बंद\s+(?:करो|करें|कीजिए|कर\s+दो|कर\s+दीजिए)|நிறுத்து(?:ங்கள்|ங்க)?)\W*$")


def away(t: str, slot_of) -> tuple[str, set[str], bool]:
    """(the message without the days that are ruled out, the times of day that are ruled out, was a whole day ruled out).
    "Not in tomorrow morning" rules out the morning and leaves the rest of tomorrow open."""
    rest, slots, whole_day = t, set(), False
    for m in _AWAY.finditer(t):
        if not _NEGATED.search(m[0]):
            continue
        clause = m[0] + re.split(r"[,.!;।]", t[m.end():], maxsplit=1)[0]
        slot = slot_of(clause)
        if slot:
            slots.add(slot)
        else:
            rest, whole_day = rest.replace(m[0], " , ", 1), True
    return rest, slots, whole_day
