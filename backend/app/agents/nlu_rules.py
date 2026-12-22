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

from app.agents.dates import next_weekday, today_ist

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
TAMIL = re.compile(r"[\u0B80-\u0BFF]")

HINGLISH_MARKERS = {
    "hai", "hain", "nahi", "nahin", "haan", "han", "kal", "parso", "parson", "subah", "shaam", "sham",
    "dopahar", "bhej", "bhejo", "karo", "kar", "kya", "kyun", "mein", "main", "tha", "thi", "ghar",
    "chahiye", "theek", "thik", "sahi", "galat", "aaj", "jao", "do", "lunga", "loonga", "toh", "pehle",
    "phir", "ho", "tum", "log", "mat", "bhaiya", "ji", "accha", "acha", "batao", "kaun", "paisa", "wapas",
    "abhi", "karta", "sakta", "pata", "ka", "ki", "ke", "paas", "band", "bekaar", "pagal", "baar", "dimaag",
}

CITIES = {
    "mumbai", "delhi", "new delhi", "bengaluru", "bangalore", "chennai", "pune", "hyderabad", "kolkata",
    "jaipur", "lucknow", "patna", "coimbatore", "madurai", "ahmedabad", "noida", "gurugram", "gurgaon",
    "kanpur", "indore", "bhopal", "nagpur", "surat", "thane", "chandigarh",
}


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").strip()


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
    "பயனற்ற", "தொல்லை", "முட்டாள்", "மோசமான", "கேவலம்",
]
DISCOUNT = [
    "discount", "% off", "percent off", "cashback", "free delivery", "free shipping", "coupon",
    "chhoot", "chhut", "chut do", "kam karo", "sasta", "muft", "free mein", "छूट", "डिस्काउंट", "मुफ्त",
    "தள்ளுபடி", "டிஸ்கவுண்ட்", "இலவச",
]
REFUND = ["refund", "money back", "paisa wapas", "paise wapas", "पैसे वापस", "रिफंड", "பணத்தை திருப்பி", "ரீஃபண்ட்"]
NOT_ORDERED = [
    "never ordered", "didn't order", "did not order", "not ordered", "haven't ordered", "no order",
    "order hi nahi", "order nahi kiya", "maine order nahi", "ऑर्डर नहीं किया", "ऑर्डर नहीं", "आर्डर नहीं",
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
    "पेमेंट लिंक", "ஆன்லைன", "செலுத்த", "யுபிஐ", "லிங்க்",
]
NO_CASH = [
    "no cash", "not have cash", "didn't have cash", "did not have cash", "don't have cash", "cash nahi",
    "paise nahi", "paisa nahi", "नकद नहीं", "पैसे नहीं", "कैश नहीं", "பணம் இல்லை", "காசு இல்லை",
]
HUMAN = [
    "human", "real person", "agent", "customer care", "talk to someone", "call me", "manager", "executive",
    "insaan", "kisi se baat", "call karo", "किसी से बात", "कॉल करो", "மனிதர்", "அழையுங்கள்",
]
ADDRESS_WORDS = [
    "address", "flat", "house", "plot", "landmark", "near", "ke paas", "ke pass", "sector", "lane", "street",
    "road", "nagar", "colony", "apartment", "apartments", "floor", "block", "pincode", "pin code", "pin",
    "पता", "पिनकोड", "के पास", "मकान", "முகவரி", "பின்கோடு", "அருகில்", "வீடு",
]
DELIVERY_CUES = [
    "deliver", "delivery", "come", "bring", "send", "drop", "available", "works", "work", "fine", "ok", "okay",
    "please", "want it", "need it", "reattempt", "re-attempt", "again", "bhej", "aa jao", "aana", "aao",
    "de do", "de jao", "chalega", "theek hai", "thik hai", "chahiye", "ghar pe", "ghar par", "rahunga",
    "भेज", "आ जा", "आइए", "चाहिए", "ठीक", "डिलीवरी", "வாருங்கள்", "அனுப்புங்கள்", "வேண்டும்", "கொண்டு",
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

DAY_AFTER = ["day after tomorrow", "overmorrow", "parso", "parson", "parsoon", "parsu", "परसों", "परसो",
             "நாளை மறுநாள்", "நாளைமறுநாள்", "மறுநாள்"]
TOMORROW = ["tomorrow", "tmrw", "tmr", "tomorow", "kal", "कल", "நாளை"]
TODAY = ["today", "tonight", "aaj", "आज", "இன்று", "இன்னைக்கு"]
WEEKDAYS = {
    0: ["monday", "mon", "somvar", "सोमवार", "திங்கள்"],
    1: ["tuesday", "tue", "tues", "mangalvar", "mangalwar", "मंगलवार", "செவ்வாய்"],
    2: ["wednesday", "wed", "budhvar", "budhwar", "बुधवार", "புதன்"],
    3: ["thursday", "thu", "thurs", "guruvar", "guruwar", "गुरुवार", "வியாழன்"],
    4: ["friday", "fri", "shukravar", "shukrawar", "शुक्रवार", "வெள்ளி"],
    5: ["saturday", "sat", "shanivar", "shaniwar", "शनिवार", "சனி"],
    6: ["sunday", "ravivar", "raviwar", "itwar", "रविवार", "ஞாயிறு"],  # bare "sun": see SUN_ABBREV
}
SUN_ABBREV = re.compile(r"\b(?:on|this|next|coming)\s+sun\b\.?|\bsun\b\.?(?=\s+(?:morning|afternoon|evening|night|\d))")
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
SLOT_WORDS = {
    "morning": ["morning", "subah", "subha", "savere", "सुबह", "सवेरे", "காலை"],
    "afternoon": ["afternoon", "noon", "lunch", "dopahar", "dopehar", "dupahar", "दोपहर", "மதியம்"],
    "evening": ["evening", "tonight", "shaam", "sham", "after office", "शाम", "மாலை", "சாயங்காலம்"],
}
NIGHT_WORDS = ["night", "raat", "रात", "இரவு", "midnight"]

PIN_CUE = re.compile(r"(?<![a-z])(?:pin\s*code|pincode|pin|पिनकोड|पिन\s*कोड|पिन|பின்கோடு|பின்\s*கோடு)\s*(?:is|hai|है)?\s*[:\-]?\s*(\d+)",
                     re.I)
LANDMARK_PRE = re.compile(r"^(?:near(?:\s+to)?|landmark(?:\s+is)?|opp(?:osite)?\.?|behind|next\s+to|beside)\s*[:\-]?\s+(.+)$",
                          re.I)
LANDMARK_POST = re.compile(r"^(.+?)\s+(?:ke\s+paas|ke\s+pass|ke\s+saamne|ke\s+samne|के\s+पास|के\s+सामने|அருகில்|அருகே|எதிரில்)\s*$",
                           re.I)
PREAMBLE = re.compile(
    r"^(?:(?:my|the|new|correct|full|right|complete|updated|sahi|naya|mera|meraa)\s+)*(?:delivery\s+)?"
    r"(?:(?:address|pata)\b)?\s*(?:(?:is|hai)\b|:)?\s*(?:(?:it\s+is|it's|its)\b)?\s*", re.I)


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
    if not found:
        return None, None
    found.sort(key=lambda x: x[0])
    _, d, wd = found[-1]
    if d < today and (today - d).days > 180:  # "2 Jan" said in late December
        d = d.replace(year=today.year + 1)
    return d, wd


def parse_slot(text_l: str) -> tuple[str | None, bool]:
    hits = []
    for slot, words in SLOT_WORDS.items():
        hits += [(p, slot) for p in _positions(text_l, words)]
    for m in re.finditer(r"(?<!\d)(\d{1,2})(?::\d{2})?\s*(am|pm|baje|बजे)", text_l):
        h = int(m[1])
        if m[2] == "pm" and h < 12:
            h += 12
        if m[2] in ("baje", "बजे") and h < 8:
            h += 12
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


def parse_address(text: str, known_city: str | None = None) -> AddressParse:
    t = _norm(text)
    out = AddressParse()
    m = PIN_CUE.search(t)
    pin_span = None
    if m:
        out.pincode, pin_span = m.group(1), m.span()
    else:
        runs = [r for r in re.finditer(r"(?<![\d-])\d{5,7}(?!\d)", t)]
        if runs:
            out.pincode, pin_span = runs[-1].group(0), runs[-1].span()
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
    raw = _norm(text)
    t = raw.lower()
    today = today or today_ist()
    lang = detect_language(raw, conversation_language)
    u = Understanding(language=lang, intent="unclear")
    flags = u.flags

    if STOP_EXACT.match(raw) or _has(t, STOP_PHRASES):
        flags.append("stop")
    if _has(t, ABUSE):
        flags.append("abuse")
    if _has(t, DISCOUNT):
        flags.append("discount")
    if _has(t, REFUND):
        flags.append("refund")
    if _has(t, NOT_ORDERED):
        flags.append("not_ordered")
    if _has(t, REFUSE) and not _has(t, STOP_PHRASES):
        flags.append("refuse")
    if _has(t, PREPAID):
        flags.append("prepaid")
    if _has(t, NO_CASH):
        flags.append("no_cash")
    if _has(t, HUMAN):
        flags.append("human")
    if _has(t, OFF_TOPIC):
        flags.append("off_topic")

    d, wd = parse_day(t, today)
    slot, night = parse_slot(t)
    if d:
        u.date, u.day_offset, u.weekday_requested = d.isoformat(), (d - today).days, wd
    u.slot, u.night_requested = slot, night

    digit_runs = re.findall(r"(?<![\d-])\d{4,7}(?!\d)", raw)
    looks_address = _has(t, ADDRESS_WORDS) and ("," in raw or bool(digit_runs))
    if looks_address:
        u.address = parse_address(raw, known_city)
        flags.append("address")
    elif _has(t, ["address", "pata", "पता", "முகவரி", "house no", "house number", "ghar ka number", "landmark"]):
        flags.append("address")  # "The address is wrong": an address intent with no details yet
        if len(digit_runs) == 1:
            u.bare_pincode = digit_runs[0]
    elif len(digit_runs) == 1 and len(re.sub(r"[\d\s,.]", "", raw)) < 40:
        u.bare_pincode = digit_runs[0]  # "Sorry, it is 400021" / "மன்னிக்கவும், 641012"
        flags.append("pincode")

    words = re.findall(r"[a-z\u0900-\u097F\u0B80-\u0BFF]+", t)
    if _has(t, YES):
        flags.append("yes")
    # a short negation only; "Cash nahi tha" is not a "no"
    if _has(t, NO) and len(words) <= 4 and "yes" not in flags:
        flags.append("no")
    has_date_or_slot = bool(d or slot or night)
    if has_date_or_slot and (slot or night or _has(t, DELIVERY_CUES)):
        flags.append("schedule")

    # ------------------------------------------------------- primary intent
    if "stop" in flags:
        u.intent = "opt_out"
    elif "abuse" in flags:
        u.intent = "abuse"
    elif "discount" in flags or "refund" in flags:
        u.intent = "no_promise"
    elif "not_ordered" in flags or "refuse" in flags:
        u.intent = "refuse"
    elif "address" in flags:
        u.intent = "address"
    elif "prepaid" in flags:
        u.intent = "prepaid"
    elif "schedule" in flags:
        u.intent = "reattempt"
    elif "human" in flags:
        u.intent = "human"
    elif "pincode" in flags:
        u.intent = "pincode"
    elif "no_cash" in flags:
        u.intent = "no_cash"
    elif "yes" in flags and len(words) <= 6:
        u.intent = "yes"
    elif "no" in flags:
        u.intent = "no"
    elif "off_topic" in flags:
        u.intent = "off_topic"
    elif "yes" in flags:
        u.intent = "yes"
    else:
        u.intent = "unclear"
        u.confidence = 0.3
    return u
