"""Outbound guard rails. Every message leaving the system passes through check_outgoing."""
from __future__ import annotations

import re

# affirmative promises nobody is allowed to make (brief: no refunds, discounts, free delivery)
FORBIDDEN = [
    r"\b\d{1,2}\s*%\s*(?:off|discount)",
    r"\b(?:we|i)\s*(?:will|'ll|can|shall)\s+(?:give|offer|provide|process|issue|arrange)\s+(?:you\s+)?(?:a\s+)?(?:\d+%?\s*)?(?:refund|discount|cashback)",
    r"\bfree\s+(?:delivery|shipping)\b",
    r"\brefund\s+(?:will be|has been|is)\s+(?:processed|issued|initiated|credited)",
    r"\bdiscount\s+(?:of|applied)\b",
    r"\bguarantee[d]?\b",
    # refund as a verb or an outcome: "we will refund you", "we'll fully refund", "you'll get your money back".
    # The look-ahead keeps honest refusals ("we can not refund", "we will never refund") allowed.
    r"\b(?:we|i)\s*(?:will|'ll|can|shall|are\s+going\s+to|am\s+going\s+to)(?!\s+(?:not|never)\b)\s+(?:\w+\s+){0,3}?(?:refund|reimburse)",
    r"\byou\s*(?:will|'ll|are\s+going\s+to)\s+(?:get|receive)\s+(?:\w+\s+){0,3}?(?:refund|money\s+back|cashback|discount)",
    r"\b(?:full|complete|100\s*%)\s+(?:refund|money\s+back)\b(?!\s+(?:is\s+)?not)",
    r"paise?\s+wapas\s+(?:mil\s+jayenge|milenge|kar\s+denge|de\s+denge)", r"पैसे\s+वापस\s+(?:मिल\s+जाएंगे|मिलेंगे|कर\s+देंगे)",
    r"பணம்\s+(?:திருப்பி\s+)?(?:தருகிறோம்|கிடைக்கும்)",
    r"मुफ्त\s*डिलीवरी", r"छूट\s+(?:देंगे|मिलेगी|दे\s+देंगे)", r"रिफंड\s+(?:मिलेगा|देंगे)",
    r"discount\s+(?:de\s+denge|milega|dunga)", r"refund\s+(?:milega|de\s+denge)",
    r"தள்ளுபடி\s+(?:தருகிறோம்|கிடைக்கும்)", r"இலவச\s+டெலிவரி",
]
FORBIDDEN_RE = [re.compile(p, re.I) for p in FORBIDDEN]


def check_outgoing(text: str) -> list[str]:
    """Returns the list of violated rules (empty when the message is safe to send)."""
    return [p.pattern for p in FORBIDDEN_RE if p.search(text or "")]
