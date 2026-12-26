"""Deterministic understanding of customer messages in English, Hindi (Devanagari),
Hinglish (Roman) and Tamil.

This runs locally on every message, so the safety-critical signals (STOP, abuse,
discount requests, refusals) never depend on a third-party model, and addresses are
parsed without sending them anywhere. When it cannot place a message, the agent may
ask the LLM (on a redacted copy) for a second opinion.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

from app.agents import everyday, opt_out
from app.agents import intent_ideas as ideas
from app.agents import intent_patterns as ip
from app.agents.dates import next_weekday, today_ist
from app.agents.spelling import standardise

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
TAMIL = re.compile(r"[\u0B80-\u0BFF]")

HINGLISH_MARKERS = {
    "hai", "hain", "nahi", "nahin", "haan", "han", "kal", "parso", "parson", "subah", "shaam", "sham",
    "dopahar", "bhej", "bhejo", "karo", "kar", "kya", "kyun", "mein", "main", "tha", "thi", "ghar",
    "chahiye", "theek", "thik", "sahi", "galat", "aaj", "jao", "do", "lunga", "loonga", "toh", "pehle",
    "phir", "ho", "tum", "log", "mat", "bhaiya", "ji", "accha", "acha", "batao", "kaun", "paisa", "wapas",
    "mujhe", "maine", "mera", "meri", "mere", "se", "ne", "baat", "karni", "karna", "kisi", "koi", "aur", "kiya", "paise",
    "nhi", "hoon", "yeh", "baad", "dunga", "pagar", "tankhwah", "hoga", "hogi", "baarish", "barish", "abhi", "karta", "sakta", "pata", "ka", "ki", "ke", "paas", "band", "bekaar", "pagal", "baar", "dimaag",
    "dusra", "dusre", "dusri", "doosra", "doosre", "doosri", "pe", "pate", "rahunga", "rahungi",
}

CITIES = {
    "mumbai", "delhi", "new delhi", "bengaluru", "bangalore", "chennai", "pune", "hyderabad", "kolkata",
    "jaipur", "lucknow", "patna", "coimbatore", "madurai", "ahmedabad", "noida", "gurugram", "gurgaon",
    "kanpur", "indore", "bhopal", "nagpur", "surat", "thane", "chandigarh",
}


def _norm(text: str) -> str:
    # phone keyboards type a curly apostrophe: "don’t message me" must read like "don't message me"
    return unicodedata.normalize("NFC", text or "").replace("\u2019", "'").replace("\u2018", "'").strip()


def _has(text_l: str, words: list[str]) -> bool:
    """Latin words match on word boundaries; Indic phrases match as substrings."""
    return bool(_positions(text_l, words))


def _positions(text_l: str, words: list[str]) -> list[int]:
    out = []
    for w in words:
        if re.search(r"[a-z0-9]", w):
            pattern = rf"(?<![a-z]){re.escape(w)}(?![a-z])"
        elif DEVANAGARI.search(w):
            # leading boundary ("कल" not in "निकल"); short words need both ("जी" not in "जीता")
            pattern = rf"(?<![\u0900-\u097F]){re.escape(w)}" + (r"(?![\u0900-\u097F])" if len(w) <= 2 else "")
        elif w == "ரத்து":  # "cancel" is also the middle of நேரத்துக்கு, "at the time"
            pattern = r"(?<![\u0B80-\u0BFF])ரத்து"
        else:
            pattern = re.escape(w)  # Tamil is agglutinative: match stems as substrings
        out += [m.start() for m in re.finditer(pattern, text_l)]
    return out


def detect_language(text: str, fallback: str = "en") -> str:
    t = _norm(text)
    if TAMIL.search(t):
        return "ta"
    if DEVANAGARI.search(t):
        return "hi"
    words = re.findall(r"[a-z]+", t.lower())
    if not words:
        return fallback
    hits = sum(1 for w in words if w in HINGLISH_MARKERS)
    english_hits = sum(1 for w in words if w in {"the", "is", "it", "i", "you", "my", "please", "want", "will",
                                                    "and", "was", "this", "deliver", "address", "yes", "correct"})
    if hits >= 2 or (hits == 1 and english_hits == 0 and len(words) <= 4):
        return "hinglish"
    if len(words) <= 2 and hits == 0 and english_hits == 0:
        return fallback  # "STOP", "ok" ... keep the conversation language
    return "en"


# ----------------------------------------------------------------- lexicons
STOP_EXACT = re.compile(r"^\s*(stop|unsubscribe|opt[\s-]?out|stop all|stopp+)\s*[.!]*\s*$", re.I)
STOP_PHRASES = [
    "stop messaging", "stop sending", "stop texting", "stop message", "stop messages", "stop msg",
    "stop contacting", "unsubscribe", "opt out", "opt-out", "don't message", "dont message", "do not message",
    "don't text", "do not contact", "never message", "stop bhejna", "message mat", "msg mat", "message band",
    "messages band", "bhejna band", "मैसेज मत", "संदेश मत", "मैसेज बंद", "மெசேஜ் அனுப்ப வேண்டாம்",
    "செய்தி அனுப்ப வேண்டாம்", "மெசேஜ் வேண்டாம்",
    # added after the first held-out run (h44): plural / polite forms and "do not contact"
    "செய்திகள் அனுப்ப வேண்டாம்", "செய்திகளை அனுப்ப வேண்டாம்", "மெசேஜ்கள் அனுப்ப வேண்டாம்",
    "தொடர்பு கொள்ள வேண்டாம்", "संदेश न भेज", "मैसेज न भेज", "संपर्क मत", "message na bhej", "messages mat",
]
ABUSE = [
    "idiot", "idiots", "stupid", "useless", "go to hell", "worst company", "bloody", "damn", "shit", "fuck",
    "fucking", "bastard", "moron", "rubbish", "nonsense", "pathetic", "scam", "fraud", "shut up",
    "pagal", "bekaar", "bekar", "bakwas", "dimaag mat khao", "dimag mat khao", "ullu", "kamina", "chup",
    "gadha", "bewakoof log", "tum log bekaar", "pareshan mat",
    "बेकार", "पागल", "बकवास", "परेशान मत", "बेवकूफ", "कमीने", "चुप",
    "முட்டாளுங்க", "முட்டாள்கள்", "முட்டாளா", "அறிவு கெட்ட", "அறிவுகெட்ட", "பொறுக்கி", "dimaag kharab hai", "dimag kharab hai", "दिमाग खराब है", "நாய்களா", "கேவலமா", "மோசமா", "அறிவில்ல", "மூளை இல்ல", "அறிவே இல்ல", "வேஸ்ட் சர்வீஸ்", "waste service", "ghatiya", "घटिया", "third class", "பயனற்ற", "தொல்லை", "முட்டாள்", "மோசமான", "கேவலம்",
]
DISCOUNT = [
    "discount", "% off", "percent off", "cashback", "free delivery", "free shipping", "coupon",
    "chhoot", "chhut", "chut do", "kam karo", "sasta", "muft", "free mein", "छूट", "डिस्काउंट", "मुफ्त",
    "தள்ளுபடி", "டிஸ்கவுண்ட்", "இலவச",
]
REFUND = ["refund", "money back", "paisa wapas", "paise wapas", "पैसे वापस", "रिफंड", "பணத்தை திருப்பி", "பணம் திரும்ப", "காச திருப்பி", "காசை திருப்பி", "பணம் திருப்பி", "பைசா வாபஸ்", "पैसा वापस", "paisa waapas", "paise wapis", "ரீஃபண்ட்"]
NOT_ORDERED = [
    "never ordered", "didn't order", "did not order", "not ordered", "haven't ordered", "no order",
    "order hi nahi", "order nahi kiya", "maine order nahi", "ऑर्डर नहीं किया",  # not a bare "ऑर्डर नहीं": "ऑर्डर नहीं मिला" = not received
    "ஆர்டர் செய்யவில்லை", "ஆர்டர் பண்ணல",
]
REFUSE = [
    "don't want", "dont want", "do not want", "no longer want", "not interested", "cancel", "return it",
    "send it back", "take it back", "nahi chahiye", "nahin chahiye", "nai chahiye", "wapas le jao",
    "wapas bhej", "cancel karo", "नहीं चाहिए", "वापस ले जाइए", "वापस ले जाओ", "रद्द", "कैंसल",
    "வேண்டாம்", "திருப்பி அனுப்பு", "ரத்து", "கேன்சல்",
]
PREPAID = [
    "online", "upi", "pay now", "payment link", "pay link", "prepaid", "card", "gpay", "google pay", "phonepe",
    "paytm", "net banking", "pay online", "pay kar", "pay karta", "link bhej", "ऑनलाइन", "भुगतान", "यूपीआई",
    "पेमेंट लिंक", "ஆன்லைன", "செலுத்த", "யுபிஐ", "லிங்க்", "ஜிபே", "ஜீபே", "கூகுள் பே", "போன்பே", "ஃபோன்பே", "பேடிஎம்",
]
NO_CASH = [
    "no cash", "not have cash", "didn't have cash", "did not have cash", "don't have cash", "cash nahi",
    "paise nahi", "paisa nahi", "नकद नहीं", "पैसे नहीं", "कैश नहीं", "பணம் இல்லை", "காசு இல்லை",
]
HUMAN = [
    "human", "real person", "phone karwa", "phone karwao", "phone karwaiye", "phone karwa do", "call karwa", "call karwao", "call karwaiye", "फोन करवा", "फ़ोन करवा", "कॉल करवा", "साहब से बात", "sahab se baat", "senior", "सीनियर", "ஆபீசர்", "மேனேஜர்", "போன் பண்ண சொல்லு", "கால் பண்ண சொல்லு", "agent", "customer care", "talk to someone", "call me", "manager", "executive",
    "insaan", "kisi se baat", "call karo", "किसी से बात", "कॉल करो", "மனிதர்", "அழையுங்கள்",
]
ADDRESS_WORDS = [
    "address", "flat", "house", "plot", "landmark", "near", "ke paas", "ke pass", "sector", "lane", "street",
    "road", "nagar", "colony", "apartment", "apartments", "floor", "block", "pincode", "pin code", "pin",
    "पता", "पिनकोड", "के पास", "मकान", "முகவரி", "பின்கோடு", "அருகில்", "வீடு", "அபார்ட்மெண்ட்", "மாடி", "தெரு", "நகர்",
    "अपार्टमेंट", "मंज़िल", "मंजिल", "कॉलोनी",
]
DELIVERY_CUES = [
    "deliver", "delivery", "come", "bring", "send", "drop", "available", "works", "work", "fine", "ok", "okay",
    "please", "want it", "need it", "reattempt", "re-attempt", "again", "bhej", "aa sakte", "aa sakta", "aa sakti", "आ सकते", "आ सकता", "வர முடியுமா", "வரலாம்", "வந்துடுங்க", "அனுப்பு", "கொடு", "குடு", "வாங்க", "வரட்டும்", "de jana", "de jaana", "de dena", "dena", "देना", "दे जा", "laana", "drop", "bhejna", "bhejiye", "bhejo", "laana", "भेजना", "भेजिए", "aa jao", "aana", "aao", "le aana", "le aao",
    "de do", "de jao", "chalega", "theek hai", "thik hai", "chahiye", "milunga", "milungi", "milenge", "chance", "ghar pe", "ghar par", "rahunga",
    "भेज", "ले आ", "आ जा", "मिलूँगा", "मिलूंगा", "मिलूँगी", "मिलूंगी", "पहुँचा", "पहुंचा", "दे देना", "दे जाना", "आइए", "चाहिए", "ठीक", "डिलीवरी", "வாருங்கள்", "அனுப்புங்கள்", "வேண்டும்", "கொண்டு", "குடுங்க", "கொடுங்க", "குடுத்து", "கொடுத்து",
    "டெலிவரி", "சரி",
]
YES = [
    "yes", "yeah", "yep", "yup", "ya", "correct", "right", "ok", "okay", "confirm", "confirmed", "sure",
    "go ahead", "proceed", "done", "haan", "haa", "han", "ha", "ji", "ji haan", "sahi", "theek", "thik",
    "bilkul", "kar do", "हाँ", "हां", "जी", "सही", "ठीक", "बिल्कुल", "ஆம்", "ஆமாம்", "சரி", "ஓகே",
]
NO = [
    "no", "nope", "nah", "not correct", "wrong", "incorrect", "nahi", "nahin", "na", "galat", "mat",
    "नहीं", "ना", "गलत", "இல்லை", "தவறு", "வேண்டாம்",
]
OFF_TOPIC = [
    "cricket", "match", "score", "movie", "weather", "recommend", "joke", "news", "politics", "election",
    "phone batao", "accha phone", "good phone", "मैच", "मौसम", "फिल्म", "மேட்ச்", "படம்", "வானிலை",
]

DAY_AFTER = ["day after tomorrow", "day after will", "day after is", "day after works", "day after please", "day after pls", "the day after", "overmorrow", "parso", "parson", "parsoon", "parsu", "परसों", "परसो",
             "நாளை மறுநாள்", "நாளைமறுநாள்", "மறுநாள்"]
TOMORROW = ["tomorrow", "tmrw", "tmr", "tomorow", "kal", "कल", "நாளை"]
TODAY = ["today", "tonight", "aaj", "आज", "இன்று", "இன்னைக்கு"]
WEEKDAYS = {
    0: ["monday", "mon", "somvar", "सोमवार", "திங்கள்", "திங்கட்கிழமை", "திங்கக்கிழமை"],
    1: ["tuesday", "tue", "tues", "mangalvar", "mangalwar", "मंगलवार", "செவ்வாய்"],
    2: ["wednesday", "wed", "budhvar", "budhwar", "बुधवार", "புதன்"],
    3: ["thursday", "thu", "thurs", "guruvar", "guruwar", "गुरुवार", "வியாழன்", "வியாழக்கிழமை"],
    4: ["friday", "fri", "shukravar", "shukrawar", "शुक्रवार", "வெள்ளி"],
    5: ["saturday", "sat", "shanivar", "shaniwar", "शनिवार", "சனி"],
    6: ["sunday", "ravivar", "raviwar", "itwar", "रविवार", "ஞாயிறு"],  # bare "sun": see SUN_ABBREV
}
SUN_ABBREV = re.compile(r"\b(?:on|this|next|coming)\s+sun\b\.?|\bsun\b\.?(?=\s+(?:morning|afternoon|evening|night|\d))")
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
SLOT_WORDS = {
    "morning": ["morning", "forenoon", "subah", "subha", "savere", "सुबह", "सवेरे", "காலை"],
    "afternoon": ["afternoon", "noon", "lunch", "dopahar", "dopehar", "dupahar", "दोपहर", "மதியம்", "மதியத்து"],
    "evening": ["evening", "tonight", "shaam", "sham", "after office", "शाम", "மாலை", "சாயங்காலம்", "சாயந்தரம்", "சாயந்திரம்"],
}
NIGHT_WORDS = ["night", "raat", "रात", "இரவு", "midnight"]

_DAY = (r"(?:day\s+after(?:\s+tomorrow)?|tomorrow|today|(?:mon|tues|wednes|thurs|fri|satur|sun)day|kal|parso|aaj|(?:som|mangal|budh|guru|shukra|shani|ravi)[vw]ar"
        r"|कल|परसों|आज|(?:सोम|मंगल|बुध|गुरु|शुक्र|शनि|रवि)वार|(?:நாளை\s*மறுநாள்|நாளை|இன்னைக்கு|மறுநாள்|திங்கள்|செவ்வாய்|புதன்|வியாழன்|வெள்ளி|சனி)(?:க்கிழமை)?(?:க்கு)?)")
EITHER_DAY = re.compile(rf"(?<!\S)({_DAY})\s*,?\s+(?:or\s+(?:the\s+|on\s+)?|ya\s+(?:phir\s+)?|या\s+(?:फिर\s+)?|இல்லன்னா\s+|அல்லது\s+|இல்லேன்னா\s+)({_DAY})(?=[\s,.!?।]|$)")
PIN_CUE = re.compile(r"(?<![a-z])(?:pin\s*code|pincode|pin|पिनकोड|पिन\s*कोड|पिन|பின்கோடு|பின்\s*கோடு)\s*(?:is|hai|है)?\s*[:\-]?\s*(\d+)",
                     re.I)
LANDMARK_PRE = re.compile(r"^(?:near(?:\s+to)?|landmark(?:\s+is)?|opp(?:osite)?\.?|behind|next\s+to|beside)\s*[:\-]?\s+(.+)$",
                          re.I)
LANDMARK_POST = re.compile(r"^(.+?)\s+(?:ke\s+paas|ke\s+pass|ke\s+saamne|ke\s+samne|के\s+पास|के\s+सामने|அருகில்|அருகே|எதிரில்)\s*$",
                           re.I)
PREAMBLE = re.compile(
    r"^(?:(?:my|the|new|correct|full|right|complete|updated|sahi|naya|mera|meraa)\s+)*(?:delivery\s+)?"
    r"(?:(?:address|pata)\b)?\s*(?:(?:is|hai)\b|:)?\s*(?:(?:it\s+is|it's|its)\b)?\s*", re.I)


# "560 038", as some people write a pincode: after a pincode word, or as the last thing in the message
_SPLIT_PIN = re.compile(r"((?:pin\s*code|pincode|pin|पिनकोड|पिन\s*कोड|पिन|பின்கோடு|பின்\s*கோடு)\s*(?:is|hai|है)?\s*[:\-]?\s*|(?:^|[\s,\-]))(?<!\d)([1-9१-९௧-௯]\d{2})[ \-](\d{3})(?=\s*[.।!]*\s*$)"
                        r"|((?:pin\s*code|pincode|pin|पिनकोड|पिन\s*कोड|पिन|பின்கோடு|பின்\s*கோடு)\s*(?:is|hai|है)?\s*[:\-]?\s*)([1-9१-९௧-௯]\d{2})[ \-](\d{3})(?!\d)", re.I)


def _whole_pincode(text: str) -> str:
    def join(m: re.Match) -> str:
        if not m[2]:
            return f"{m[4]}{m[5]}{m[6]}"
        if not m[1].strip(" ,-") and re.search(r"\d[\s\-]*$", text[: m.start()]):
            return m[0]  # the end of a longer number, such as a phone number in groups
        return f"{m[1]}{m[2]}{m[3]}"
    return _SPLIT_PIN.sub(join, text)


def _digits(number: str | None) -> str | None:
    """५६००३८ and ௫௬௦௦௩௮ are 560038."""
    return "".join(str(unicodedata.digit(c)) for c in number) if number else number


@dataclass
class AddressParse:
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    city: str | None = None


@dataclass
class Understanding:
    language: str
    intent: str  # primary intent, see classify()
    flags: list[str] = field(default_factory=list)
    date: str | None = None
    day_offset: int | None = None
    weekday_requested: int | None = None
    slot: str | None = None
    night_requested: bool = False
    address: AddressParse = field(default_factory=AddressParse)
    bare_pincode: str | None = None
    confidence: float = 0.9
    source: str = "rules"

    def to_dict(self) -> dict:
        return asdict(self)


NUMBER_WORDS = {"1": 1, "one": 1, "ek": 1, "एक": 1, "ஒரு": 1, "two": 2, "three": 3, "four": 4, "five": 5, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5,
                "ரெண்டு": 2, "இரண்டு": 2, "மூணு": 3, "மூன்று": 3, "நாலு": 4, "நான்கு": 4, "அஞ்சு": 5, "ஐந்து": 5}
_N = "([1-9]|" + "|".join(NUMBER_WORDS) + ")"
IN_N_DAYS = re.compile(rf"(?<!\S){_N}\s+(?:days?\s+(?:from\s+(?:now|today)|later|time)|din\s+(?:ke\s+)?baad|दिन\s+(?:के\s+)?बाद|நாள்\s+(?:கழிச்சு|கழித்து|பிறகு))"
                       rf"|\b(?:in|after)\s+{_N}\s+days?\b(?!\s+of)")


def parse_day(text_l: str, today: date) -> tuple[date | None, int | None]:
    """Returns (date, weekday_requested). The last day expression in the message wins:
    'kal ghar pe nahi tha, parso subah theek hai' -> parso."""
    found: list[tuple[int, date, int | None]] = []
    covered: set[int] = set()
    for pos in _positions(text_l, DAY_AFTER):
        found.append((pos, today + timedelta(days=2), None))
        covered.update(range(pos, pos + 25))
    for pos in _positions(text_l, TOMORROW):
        if pos not in covered:
            found.append((pos, today + timedelta(days=1), None))
    for pos in _positions(text_l, TODAY):
        found.append((pos, today, None))
    for wd, words in WEEKDAYS.items():
        for pos in _positions(text_l, words):
            found.append((pos, next_weekday(wd, today) if wd != today.weekday() else today, wd))
    # "sun" alone is too ambiguous ("the sun goes down"; Hinglish "sun bhai" = "listen"):
    # count it only in a day position, e.g. "on sun", "next sun", "sun evening".
    for m in SUN_ABBREV.finditer(text_l):
        found.append((m.start(), next_weekday(6, today) if today.weekday() != 6 else today, 6))
    for m in re.finditer(r"(\d{4})-(\d{2})-(\d{2})", text_l):
        try:
            found.append((m.start(), date(int(m[1]), int(m[2]), int(m[3])), None))
        except ValueError:
            pass
    for m in re.finditer(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s*(?:of\s+)?([a-z]{3})[a-z]*", text_l):
        if m[2] in MONTHS:
            try:
                found.append((m.start(), date(today.year, MONTHS[m[2]], int(m[1])), None))
            except ValueError:
                pass
    for m in re.finditer(r"(?<!\d)(\d{1,2})[/.](\d{1,2})(?![\d/])", text_l):
        try:
            d = date(today.year, int(m[2]), int(m[1]))
            found.append((m.start(), d, None))
        except ValueError:
            pass
    for m in IN_N_DAYS.finditer(text_l):
        w = next(g for g in m.groups() if g)
        found.append((m.start(), today + timedelta(days=int(w) if w.isdigit() else NUMBER_WORDS[w]), None))
    if not found:
        return None, None
    found.sort(key=lambda x: x[0])
    _, d, wd = found[-1]
    if d < today and (today - d).days > 180:  # "2 Jan" said in late December
        d = d.replace(year=today.year + 1)
    return d, wd


_DATE_WRITTEN = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|(?<!\d)\d{1,2}(?:st|nd|rd|th)?\s*(?:of\s+)?(?:" + "|".join(MONTHS) + r")[a-z]*|(?<!\d)\d{1,2}/\d{1,2}(?![\d/])")
_DAY_WORDS = sorted({w for group in (DAY_AFTER, TOMORROW, TODAY, *WEEKDAYS.values()) for w in group}, key=len, reverse=True)
_ALL_SLOTS = sorted({w for group in SLOT_WORDS.values() for w in group}, key=len, reverse=True)
_WITH_A_DAY = re.compile(  # small words that belong to a day given as an answer: "on Monday is fine", "कल ही", "kal theek rahega"
    r"\b(?:on|by|for|me|is|it|this|that|the|only|itself|ok|okay|fine|good|best|works?|please|pls|suits|would|will|be|do|ko|ke|ka|hi|din|liye|sahi|the+k|thik|hai|rahega|chalega|ac+ha|ji|day)\b"
    r"|(?<![\u0900-\u097F])(?:को|के|का|ही|दिन|लिए|सही|ठीक|है|रहेगा|चलेगा|अच्छा|जी)(?![\u0900-\u097F])|சரி|ஓகே|தான்|நல்லது|வசதி")
_VISIT = re.compile(  # and those of a whole wish for a visit: "please deliver it tomorrow evening", "kal shaam ko bhejna"
    r"\b(?:re-?deliver\w*|deliver\w*|send|come|bring|drop|bhej\w*|bhijwa\w*|aana|aa\w{0,4}|jao|jaiye|jana|lana|laana|la[ao]|le|de|do|dena|dijiye|dijiyega|kar\w{0,4}|kijiye"
    r"|i|we|you|can|could|want|need|would|like|my|our|your|parcel|order|package|item|again|to|at|in|around|and|also|then|please|pls|plz|kripya|mera|meri|mein|me|par|pe|tak|aur|time|slot|baje|now)\b"
    r"|(?<![\u0900-\u097F])(?:भेज|आ|ला|ले|दे|दीजिए|दीजिएगा|दो|कर|करें|कीजिए|कृपया|मेरा|पार्सल|ऑर्डर|डिलीवरी|डिलीवर|समय|में|पर|और|तक|बजे)[\u0900-\u0903\u093A-\u094F]*(?:जिएगा|जिए|ना|इएगा|इए|एगा|ए|ओ|एं)?(?![\u0900-\u097F])"
    r"|(?:டெலிவரி|அனுப்பு|அனுப்ப|கொண்டு|வாங்க|வாருங்க|வர|செய்|பண்ண|பார்சல்|ஆர்டர்|தயவுசெய்து|என்|மற்றும்|நேரத்த)[\u0B80-\u0BFF]*")


def _without(text_l: str, words: list[str]) -> str:
    """The text without these words, and without the case endings Tamil adds to them."""
    for w in words:
        for pos in reversed(_positions(text_l, [w])):
            end = pos + len(w)
            if TAMIL.search(w):
                end += re.match(r"[\u0B80-\u0BFF]*", text_l[end:]).end()
            text_l = text_l[:pos] + " " + text_l[end:]
    return text_l


def _nothing_left(text_l: str) -> bool:
    return not re.sub(r"[\s\W_]+", "", text_l)


def only_a_day(text_l: str) -> bool:
    """"Tomorrow", "kal", "on Monday", "24 Dec": all the message says is a day. That answers "which day?"."""
    rest = _without(_DATE_WRITTEN.sub(" ", text_l), _DAY_WORDS)
    return rest != text_l and _nothing_left(_WITH_A_DAY.sub(" ", rest))


def _is_visit_wish(text: str) -> bool:
    """A piece that is only a wish for a visit, or only its small words. "Monday Market" and "Evening Star Flats" are not."""
    rest = _without(_without(_DATE_WRITTEN.sub(" ", text.lower()), _DAY_WORDS), _ALL_SLOTS)
    return _nothing_left(_WITH_A_DAY.sub(" ", _VISIT.sub(" ", rest)))


COME = re.compile(r"\b(?:send|come|bring|deliver|drop|bhej\w*|aana|aa\s+j\w+|le\s+aa\w*)\b|भेज|ले\s+आ|आ\s+जा|आना(?![\u0900-\u097F])|கொண்டு|வாங்க|அனுப்பு|குடுங்க")


def parse_slot(text_l: str) -> tuple[str | None, bool]:
    hits = []
    for slot, words in SLOT_WORDS.items():
        hits += [(p, slot) for p in _positions(text_l, words)]
    for m in re.finditer(r"(?<!\d)(\d{1,2})(?::\d{2})?\s*(am|pm|baje|बजे|(?:ish|\s*o\s?'?\s?clock))", text_l):
        h = int(m[1])
        if m[2] == "pm" and h < 12:
            h += 12
        if m[2] not in ("am", "pm") and (h < 8 or (h < 12 and _has(text_l, NIGHT_WORDS + SLOT_WORDS["evening"]))):
            h += 12  # "8 baje raat ko" is not the morning
        slot = "morning" if 7 <= h < 12 else "afternoon" if 12 <= h < 16 else "evening" if 16 <= h < 21 else None
        if slot:
            hits.append((m.start(), slot))
    night = _has(text_l, NIGHT_WORDS) and not hits
    if not hits:
        return None, night
    hits.sort()
    return hits[-1][1], False


def _strip_preamble(seg: str) -> str:
    # cut at the last sentence delimiter whose prefix has no digits ("The address is wrong. It is Flat 302")
    cut = 0
    for m in re.finditer(r"[.:।!]\s+", seg):
        if not re.search(r"\d", seg[: m.start()]):
            cut = m.end()
    seg = seg[cut:]
    seg = PREAMBLE.sub("", seg, count=1) if not re.match(r"^\s*\d", seg) else seg
    return seg.strip(" .-")


_NUMBERED = re.compile(r"\b(?:flat|house|plot|door|block|sector|h\.?\s?no|no)\.?\s*(?:no\.?\s*|number\s*)?[a-z]?-?\d|\b\d+[a-z]?\s*,|\d+\s*/\s*\d+|(?:मकान|फ्लैट|प्लॉट|घर)\s+(?:नंबर\s+)?\S*\d")
_CORRECTION = re.compile(r"\b(?:address|pata|landmark|pin\s?code|shifted|moved|near|opposite|behind|wrong)\b|\bke\s+paa?s\b|पता|पिनकोड|के\s+(?:पास|सामने|पीछे)|முகவரி|அட்ரஸ்|பின்கோடு|அருகில்|பக்கத்துல|எதிர")
_WEAK_WORDS = {"house", "near", "road", "lane", "floor", "block", "pin", "ke paas", "ke pass", "के पास", "मकान", "வீடு", "மாடி", "मंज़िल", "मंजिल"}


_OLD = re.compile(r"\b(?:old|previous|earlier|purana|purani|pehle\s+wal[ai])\b|पुरान|पहले\s+वाल|பழைய")
_OLD_ADDRESS = re.compile(rf"(?:{_OLD.pattern})\S*\s+(?:address|addr|pata|ghar|house|flat|पता|घर|मकान|முகவரி|அட்ரஸ்|வீடு)")  # not "behind the old market"
_WRONG = re.compile(r"\b(?:wrong|incorrect|galat)\b|गलत|தவறு")
_ADDRESS_FOLLOWS = re.compile(  # "... my new address is", "... naya address hai", "पता गलत है,", "முகவரி:"
    r"(?:\b(?:address|addr|pata)\b|(?<![\u0900-\u097F])पता(?![\u0900-\u097F])|முகவரி|அட்ரஸ்)\s*(?:(?:is|hai|(?:has\s+)?changed\s+to|should\s+be)\b|(?:यह|ये)?\s*है)?"
    r"\s*(?:(?:wrong|incorrect|galat(?:\s+hai)?)\b|गलत(?:\s+है)?|தவறு)?\s*[:,.।\-]*\s*", re.I)


def address_segments(text: str) -> set[str]:
    """Every piece of a message that holds an address, the old address too. For masking, so rather too much than too little."""
    if not parse_address(text).line1:
        return set()
    return {s.strip(" .।") for s in _norm(text).split(",") if s.strip(" .।") and not _is_visit_wish(s) and not re.fullmatch(r"\D{0,12}[\d \-]{5,8}\W*", s)}


def split_wish(text: str) -> tuple[str, str]:
    """(the address, the wish for a visit) of "please deliver tomorrow evening, my new address is Flat 12, Rose Villa".

    Without this the whole sentence became the address line. The text comes back unchanged if there is nothing to take out."""
    before = ""
    body = text
    for m in reversed(list(_ADDRESS_FOLLOWS.finditer(text))):
        head, tail = text[: m.start()], text[m.end():]
        last = re.split(r"[,.;।]", head)[-1]
        if not re.search(r"\d", re.sub(r"\d{5,}", "", tail)) or _OLD.search(last.lower()):
            continue  # no house number after it, or it introduces the old address
        if _NUMBERED.search(head.lower()) and not _OLD.search(head.lower()):
            break  # "Flat 12, Rose Villa is my address": the address came first
        if _nothing_left(head) and not _WRONG.search(m[0].lower()):
            break  # starts with "The address is": handled as before
        old = _OLD_ADDRESS.search(tail.lower())
        if old:
            tail = tail[: old.start()]
        before, body = head, tail
        break
    wishes, kept = [], []
    for piece in re.split(r"[,.;।!]\s*|\s+(?:and|aur|और|மற்றும்)\s+", before):
        if piece and piece.strip() and _is_visit_wish(re.sub(r"(?i)\b(?:my|the|new|naya|mera)\b|नया|मेरा|புதிய|என்", " ", piece)):
            wishes.append(piece.strip())
    segments = body.split(",")
    for i, seg in enumerate(segments):
        m = _NUMBERED.search(seg.lower()) if i == 0 else None
        if m and m.start() and _is_visit_wish(seg[: m.start()]) and not _nothing_left(seg[: m.start()]):
            wishes.append(seg[: m.start()].strip())  # "deliver tomorrow to Flat 12"
            seg = seg[m.start():]
        end = re.search(r"\s+(?:and|aur|और|மற்றும்)\s+(.+)$", seg)
        if end and _is_visit_wish(end[1]) and (parse_slot(end[1].lower())[0] or _without(end[1].lower(), _DAY_WORDS) != end[1].lower()):
            wishes.append(end[1])
            seg = seg[: end.start()]
        if seg.strip(" .।") and _is_visit_wish(seg) and not re.search(r"\d{5,}", seg):
            wishes.append(seg.strip())
            continue
        kept.append(seg)
    if not wishes and body == text:
        return text, ""
    return ",".join(kept).strip(), " ".join(wishes)


def _address_evidence(t: str, digit_runs: list[str]) -> int:
    """One address word can be part of a story ("the rider did not climb to the 9th floor"). Details make it an address."""
    strong = sum(_has(t, [w]) for w in ADDRESS_WORDS if w not in _WEAK_WORDS)
    weak = sum(_has(t, [w]) for w in _WEAK_WORDS)
    return min(strong, 2) + (weak > 1) + bool(_NUMBERED.search(t)) + bool(_CORRECTION.search(t)) + 2 * bool([r for r in digit_runs if len(r) >= 5])


def parse_address(text: str, known_city: str | None = None) -> AddressParse:
    t = split_wish(_whole_pincode(_norm(text)))[0]
    out = AddressParse()
    m = PIN_CUE.search(t)
    pin_span = None
    if m:
        out.pincode, pin_span = _digits(m.group(1)), m.span()
    else:
        runs = [r for r in re.finditer(r"(?<![\d-])\d{5,7}(?!\d)", t)]
        if runs:
            out.pincode, pin_span = _digits(runs[-1].group(0)), runs[-1].span()
    body = t if not pin_span else (t[: pin_span[0]] + t[pin_span[1]:])
    segments = [s.strip() for s in body.split(",")]
    segments = [s for s in segments if s and not re.fullmatch(r"[\s.।]*", s)]
    if segments:
        segments[0] = _strip_preamble(segments[0])
    line_parts: list[str] = []
    for seg in segments:
        seg = seg.strip(" .।")
        if not seg:
            continue
        inline = re.split(r"\s+(?=(?:near|landmark|opposite|opp\.?)\s)", seg, maxsplit=1, flags=re.I)
        if len(inline) == 2 and re.search(r"\d", inline[0]):  # "Flat 302 near SBI ATM"
            line_parts.append(inline[0].strip())
            seg = inline[1]
        lm = LANDMARK_PRE.match(seg) or LANDMARK_POST.match(seg)
        if lm and not out.landmark:
            out.landmark = lm.group(1).strip(" .")
            continue
        low = seg.lower()
        if low in CITIES or (known_city and low == known_city.lower()):
            out.city = seg.title() if low in CITIES else known_city
            continue
        if re.fullmatch(r"(?:pin\s*code|pincode|pin|पिनकोड|பின்கோடு)\s*(?:is|hai|है)?", low):
            continue
        line_parts.append(seg)
    if line_parts:
        out.line1 = ", ".join(line_parts)
    return out


def classify(text: str, *, today: date | None = None, conversation_language: str = "en",
             known_city: str | None = None) -> Understanding:
    raw = _whole_pincode(_norm(text))
    t = standardise(raw.lower())
    today = today or today_ist()
    lang = detect_language(raw, conversation_language)
    if lang == "en" and detect_language(t, conversation_language) == "hinglish":
        lang = "hinglish"  # "bhai pese ni h": Hinglish once the chat spelling is resolved
    u = Understanding(language=lang, intent="unclear")
    flags = u.flags

    if STOP_EXACT.match(raw) or _has(t, STOP_PHRASES) or ip.stop_messages(t) or ideas.ends_messages(t) or opt_out.leaves(raw, t) or everyday.STOP_ALONE.match(raw.lower()):
        flags.append("stop")
    if _has(t, ABUSE) and not ideas.ASKS_IF_FRAUD.search(t):
        flags.append("abuse")
    if (_has(t, DISCOUNT) and not (ideas.LAST_STATED.search(t) and ideas.refuses(t))) or ideas.LOWER_PRICE.search(t):
        flags.append("discount")
    if _has(t, REFUND):
        flags.append("refund")
    if _has(t, NOT_ORDERED) or ip.not_ordered(t):
        flags.append("not_ordered")
    either_day = EITHER_DAY.search(t)
    if either_day:
        t = EITHER_DAY.sub(r"\1 , \2", t)
    not_today = ip.NOT_TODAY.search(t)
    if not_today:  # "aaj mat bhejo": neither a day to book nor a refusal of the parcel
        t = ip.NOT_TODAY.sub(" ", t)
    not_that = ideas.NOT_THAT.search(t)
    keep = ip.keeps_order(t) or bool(ideas.NO_RETURN.search(t)) or bool(ideas.LEADING_NO.search(t) and ip.wants_it(t))
    wish = ideas.OTHER_THING_UNWANTED.sub(" ", t)
    if (_has(wish, REFUSE) or ip.not_needed(wish) or ideas.refuses(wish)) and not _has(t, STOP_PHRASES) and not keep and not not_that:
        flags.append("refuse")
    if "abuse" in flags and "refuse" in flags and ideas.PRODUCT_IS_BAD.search(t) and not ideas.AT_THE_COMPANY.search(t) and not _has(ideas.PRODUCT_IS_BAD.sub(" ", t), ABUSE):
        flags.remove("abuse")
    if (_has(t, PREPAID) or ideas.PAYS_BY_PHONE.search(t)) and ip.wants_online(t) and not ideas.rejects_online(t):
        flags.append("prepaid")
    if (_has(t, NO_CASH) or ip.cannot_pay(t) or ideas.SHORT_OF_MONEY.search(t)) and not ideas.CHARGE_WORRY.search(t) and not ideas.MONEY_IS_FINE.search(t):
        flags.append("no_cash")
    human_request = ip.asks_for_human(t) or ideas.wants_person(t, ip.declines_to_talk(t))
    if human_request or (_has(t, HUMAN) and not ip.declines_to_talk(t)):
        flags.append("human")
    off_topic_question = ip.off_topic_question(t) or bool(ideas.OTHER_BUSINESS.search(t) and ideas.ASKS.search(t) and not ideas.OUR_PARCEL.search(t)
                                                                 and not parse_slot(t)[0])  # "at a movie, can we do tomorrow evening?"
    if off_topic_question or _has(t, OFF_TOPIC):
        flags.append("off_topic")

    in_reach, away_slots, away_day = everyday.away(t, lambda part: parse_slot(part)[0])
    d, wd = parse_day(in_reach, today)
    if away_day and not d:
        flags.append("other_day")  # "I am not available tomorrow": ask for a day that works
    said = ideas.RULED_OUT.sub(" ", ip.without_greeting(t))
    slot, night = parse_slot(said)
    visits = [x for x in (parse_slot(part)[0] for part in re.split(r"[,.!?;।]+", said) if COME.search(part)) if x]
    if slot and len(set(visits)) == 1:
        slot = visits[0]  # "send it tomorrow afternoon, in the morning I am at the hospital"
    if either_day:
        d = None  # the agent asks which of the two
        flags.append("other_day")
    if d:
        u.date, u.day_offset, u.weekday_requested = d.isoformat(), (d - today).days, wd
    if ideas.BEFORE_LUNCH.search(t):
        slot = "morning"
    if not slot and not night and ideas.EVENING_HOUR.search(t):
        slot = "evening"
    if ideas.LATER_ANSWER.search(t) and not _has(t, DELIVERY_CUES):
        d = slot = None  # "I'll confirm by evening" is about the answer, not the delivery
        u.date = u.day_offset = u.weekday_requested = None
    if slot in away_slots:
        slot = None  # "not in tomorrow morning": the day is open, that time is not
        flags.append("other_day")
    u.slot, u.night_requested = slot, night

    digit_runs = [_digits(r) for r in re.findall(r"(?<![\d-])\d{4,7}(?!\d)", raw)]
    where = ideas.HOUSE_SHUT.sub(" ", ip.DONT_KNOW.sub(" ", t))
    story = bool(d or slot or ideas.SHORT_OF_MONEY.search(t) or ideas.PAYS_BY_PHONE.search(t) or ideas.off_topic(t))
    looks_address = _has(where, ADDRESS_WORDS) and ("," in raw or bool(digit_runs)) and _address_evidence(where, digit_runs) >= (2 if story else 0)
    if looks_address:
        u.address = parse_address(raw, known_city)
        flags.append("address")
        wish = split_wish(raw)[1].lower()
        wished_day, wished_slot = parse_day(wish, today)[0], parse_slot(wish)[0]
        if wished_day or wished_slot:  # both in one message: the address first, then the visit
            flags.append("visit_too")
            u.date, u.day_offset = (wished_day.isoformat(), (wished_day - today).days) if wished_day else (None, None)
            u.slot = wished_slot
    elif _has(where, ["address", "pata", "पता", "முகவரி", "house no", "house number", "ghar ka number", "landmark"]) or ideas.HOUSE_NUMBER.search(where) or ideas.DIRECTIONS.search(where) or ideas.NEW_HOME.search(where) or everyday.OTHER_ADDRESS.search(where):
        flags.append("address")  # "The address is wrong": an address intent with no details yet
        if len(digit_runs) == 1:
            u.bare_pincode = digit_runs[0]
    elif len(digit_runs) == 1 and len(re.sub(r"[\d\s,.]", "", raw)) < 40:
        u.bare_pincode = digit_runs[0]  # "Sorry, it is 400021" / "மன்னிக்கவும், 641012"
        flags.append("pincode")

    words = re.findall(r"[a-z\u0900-\u097F\u0B80-\u0BFF]+", t)
    if (_has(t, YES) or ip.agrees(t)) and ip.consents(t):
        flags.append("yes")
        if ip.explicit_consent(t):
            flags.append("consent")
    # a short negation only; "Cash nahi tha" is not a "no"
    if _has(t, NO) and len(words) <= 4 and "yes" not in flags:
        flags.append("no")
    has_date_or_slot = bool(d or slot or night)
    if has_date_or_slot and (slot or night or _has(t, DELIVERY_CUES) or ip.AT_HOME.search(t) or ideas.COME_AGAIN.search(t) or ideas.TRY.search(t) or everyday.IN_THAT_DAY.search(t)):
        flags.append("schedule")
    elif d and not flags and only_a_day(t):
        flags += ["schedule", "day_only"]
    if "other_day" not in flags and (not_today or ip.other_day(t) or ideas.NEXT_DAY.search(t)):
        flags.append("other_day")
    if ideas.COME_AGAIN.search(t):
        flags.append("again")
    if not flags and (not_that or ideas.LEADING_NO.search(t)):
        flags.append("no")

    # ------------------------------------------------------- primary intent
    if "stop" in flags:
        u.intent = "opt_out"
    elif "abuse" in flags:
        u.intent = "abuse"
    elif "discount" in flags or "refund" in flags:
        u.intent = "no_promise"
    elif human_request:  # before the rest: "I don't want a bot, get me a person" is not a refusal of the parcel
        u.intent = "human"
    elif "not_ordered" in flags or "refuse" in flags:
        u.intent = "refuse"
    elif off_topic_question:  # "will it rain tomorrow morning?" names a day and a slot but books nothing
        u.intent = "off_topic"
    elif "address" in flags:
        u.intent = "address"
    elif "prepaid" in flags:
        u.intent = "prepaid"
    elif "schedule" in flags or "other_day" in flags or "again" in flags:
        u.intent = "reattempt"
    elif keep or ideas.HOLD_IT.search(t):
        u.intent = "keep_order"
    elif "human" in flags:
        u.intent = "human"
    elif "pincode" in flags:
        u.intent = "pincode"
    elif "no_cash" in flags:
        u.intent = "no_cash"
    elif ideas.NO_USE_NOW.search(t):
        u.intent = "refuse"
    elif ideas.off_topic(t):
        u.intent = "off_topic"
    elif ideas.INSULT.search(t) and not ideas.ASKS_IF_FRAUD.search(t):
        u.intent = "abuse"
    elif "yes" in flags and len(words) <= 6:
        u.intent = "yes"
    elif ip.wants_it(t) and "yes" not in flags and ip.UNDECIDED.search(t) and not ideas.LEADING_NO.search(t):
        u.intent, u.confidence = "unclear", 0.3  # "let me ask my husband if we still need it"
    elif ip.wants_it(t) and "yes" not in flags:  # "no, I want it"
        u.intent = "keep_order"
    elif ("no" in flags or ("yes" not in flags and ideas.rejects_online(t))) and not ideas.NOT_A_NO.search(t):
        u.intent = "no"
    elif "off_topic" in flags:
        u.intent = "off_topic"
    elif "yes" in flags:
        u.intent = "yes"
    else:
        u.intent = "unclear"
        u.confidence = 0.3
    return u
