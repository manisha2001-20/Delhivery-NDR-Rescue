"""Chat spelling to standard spelling, before intent matching ("plz cancl krdo, pese ni h" -> "please cancel kar do, paise nahi hai").

Used for matching only: addresses are parsed from the customer's own text. Two steps: a table of common chat and
Hinglish variants, then a one-letter correction towards the words that decide an intent. Yes-words are never
corrected: a typo must not turn into consent.
"""
from __future__ import annotations

import re

_VARIANTS = {
    # English chat spelling and missing apostrophes
    "pls": "please", "plz": "please", "plss": "please", "pleas": "please", "u": "you", "ur": "your", "r": "are",
    "dont": "don't", "didnt": "didn't", "doesnt": "doesn't", "cant": "can't", "couldnt": "couldn't", "wont": "won't",
    "isnt": "isn't", "wasnt": "wasn't", "havent": "haven't", "hasnt": "hasn't", "im": "i'm", "ive": "i've", "hav": "have",
    "wnt": "want", "wanna": "want to", "tmrw": "tomorrow", "tmr": "tomorrow", "tmw": "tomorrow", "tomoro": "tomorrow",
    "tomorow": "tomorrow", "2moro": "tomorrow", "tommorow": "tomorrow", "tommorrow": "tomorrow", "tdy": "today", "mrng": "morning", "mrning": "morning", "evng": "evening",
    "evng.": "evening", "eve": "evening", "aftrnoon": "afternoon", "delvery": "delivery", "delivry": "delivery", "adress": "address",
    "addr": "address", "msgs": "messages", "msg": "message", "acc": "account", "num": "number", "smone": "someone", "sum1": "someone",
    "thats": "that's", "its": "it's", "whats": "what's", "wheres": "where's", "youre": "you're", "theyre": "they're", "arent": "aren't", "wouldnt": "wouldn't", "shouldnt": "shouldn't",
    "tht": "that", "dat": "that", "wat": "what", "wen": "when", "wht": "what", "pkg": "package", "adrs": "address", "adres": "address", "yr": "yaar", "msging": "messaging", "mesage": "message", "mesages": "messages", "txt": "text", "txting": "texting",
    "nooo": "no", "noo": "no", "idk": "i don't know", "dunno": "don't know",
    "thx": "thanks", "tnx": "thanks", "ty": "thank you", "gud": "good", "coz": "because", "bcz": "because", "abt": "about", "nw": "now", "dnt": "don't", "delivr": "deliver",
    # Hinglish: the same word has many Latin spellings
    "ni": "nahi", "nhi": "nahi", "nai": "nahi", "nahee": "nahi", "nahin": "nahi", "nhin": "nahi", "nehi": "nahi",
    "h": "hai", "he": "he", "mene": "maine", "mne": "maine", "meine": "maine", "mjhe": "mujhe", "muje": "mujhe",
    "mujhko": "mujhe", "abi": "abhi", "pese": "paise", "paisey": "paise", "pesa": "paisa", "pas": "paas",
    "kr": "kar", "kro": "karo", "krdo": "kar do", "krdu": "kar du", "krna": "karna", "krni": "karni", "krta": "karta", "krwa": "karwa",
    "krva": "karwa", "krwado": "karwa do", "kardo": "kar do", "karado": "kara do", "kardijiye": "kar dijiye", "krdijiye": "kar dijiye",
    "bnd": "band", "kl": "kal", "subh": "subah", "subha": "subah", "sham": "shaam", "dophar": "dopahar", "dopher": "dopahar", "dophr": "dopahar", "duphar": "dopahar", "dupher": "dopahar", "skte": "sakte", "skta": "sakta", "skti": "sakti", "rha": "raha", "rhi": "rahi", "rhe": "rahe", "bhjna": "bhejna", "bhjo": "bhejo", "jldi": "jaldi", "btao": "batao", "btado": "bata do", "chahye": "chahiye", "mngwaya": "mangwaya", "prsn": "parso", "parson": "parso", "lautado": "lauta do", "lautadijiye": "lauta dijiye", "bhejdo": "bhej do",
    "bhjdo": "bhej do", "bhej0": "bhejo", "chaiye": "chahiye", "chahie": "chahiye", "chaheye": "chahiye", "cahiye": "chahiye",
    "chiye": "chahiye", "prso": "parso", "kisise": "kisi se", "zaroorat": "zarurat", "jarurat": "zarurat", "jaroorat": "zarurat",
    "zarurt": "zarurat", "tankha": "tankhwah", "cncl": "cancel", "cancle": "cancel", "vapas": "wapas", "vapis": "wapas", "wapis": "wapas",
}
# One wrong, missing, extra or swapped letter is repaired towards these. Long words only, and never a yes-word.
_KEYWORDS = ["address", "afternoon", "another", "cancel", "connect", "customer", "deliver", "delivery", "evening", "manager",
             "message", "messages", "morning", "officer", "ordered", "parcel", "payment", "reschedule", "return", "salary",
             "someone", "supervisor", "tomorrow", "unsubscribe", "chahiye", "dopahar", "mangwaya", "zarurat"]
_REAL_WORDS = {"manage", "managed", "manages", "cancer", "returns", "delivers", "delivered", "order", "massage", "massages", "mourning",
               "evenings", "mornings", "customers", "managers", "parcels", "payments", "cancels", "connects", "officers", "messaged",
               "bordered", "customer's", "message's", "addressed", "salary's", "salaries", "conduct", "office"}


def _near(a: str, b: str) -> bool:
    """Edit distance 1, counting two swapped neighbours as one edit."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return (a[i + 1:] == b[i:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i + 1:]
            or (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:]))


def _fix(m: re.Match) -> str:
    w = m[0]
    if w in _VARIANTS:
        return _VARIANTS[w]
    if len(w) >= 5 and w not in _REAL_WORDS and w not in _KEYWORDS:
        for k in _KEYWORDS:
            if k[0] == w[0] and _near(w, k):
                return k
    return w


# English words that Hindi and Tamil write in several ways
_LOANS = [(re.compile(r"\b(?:shipment|consignment)(?=s?\b)"), "parcel"), (re.compile(r"शिपमेंट"), "पार्सल"), (re.compile(r"ஷிப்மெ(?:ண்|ன்)ட்"), "பார்சல்"),
          (re.compile(r"(?<=[a-z] )n(?= [a-z])"), "and"), (re.compile(r"वापि(?=स)"), "वाप"), (re.compile(r"வேணா(?:ம்|ங்க)?(?![\u0B80-\u0BFF])"), "வேண்டாம்"), (re.compile(r"तड़के"), "सुबह"),
          (re.compile(r"(?:^|(?<=[,.!;]\s)|(?<=[,.!;])|(?<=\band\s))ill(?=\s+(?:pay|be|take|do|come|send|collect|call|tell|let|keep|have|get)\b)"), "i'll"),
          (re.compile(r"(?<![\u0900-\u097F])साम(?![\u0900-\u097F])"), "शाम"), (re.compile(r"(?<=ठीक )हे(?![\u0900-\u097F])"), "है"), (re.compile(r"(?<![\u0900-\u097F])नही(?![\u0900-\u097F])"), "नहीं"),
          (re.compile(r"कै(?:ं|न्)सि?ल|केंसि?ल"), "कैंसल"), (re.compile(r"रि(?:ट|टर)न(?![\u0900-\u097F])"), "रिटर्न"), (re.compile(r"கே(?:ன்|ண்)ச(?:ல்|ில்)|கான்சல்"), "கேன்சல்"), (re.compile(r"ரிட(?:ர்|ன)ன்?(?=[\s,.!?]|$)|ரிட்டன்(?=[\s,.!?]|$)"), "ரிட்டர்ன்")]


def _loans(t: str) -> str:
    for pattern, word in _LOANS:
        t = pattern.sub(word, t)
    return t


def standardise(text_l: str) -> str:
    out = re.sub(r"(?<![a-z0-9'])[a-z][a-z']*(?![a-z0-9'])", _fix, text_l)
    return re.sub(r"\bbat\s+(?=(?:kar|ho|cheet))", "baat ", _loans(out))
