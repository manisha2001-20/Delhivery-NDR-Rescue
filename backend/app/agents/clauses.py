"""A message is read clause by clause, against what the agent has just proposed.

People answer and then explain: "yes, send it back, my brother got one already", "the second one. I work from home".
Read as one bag of words, the explanation hides the answer. Three questions are answered here:

- rejects(text, proposal): is the proposed action itself turned down ("don't send it", when a return was proposed)?
- agrees_then_explains(text, proposal): is there a clear yes, with reasons for exactly that action, and nothing else?
- picks(text): which of two offered options is chosen, also when a reason follows?

Consent stays strict. The yes comes first, alone in its clause. Every clause after it must be a known reason for the
proposed action ("I'll be home" for a delivery, "my brother got one" for a return) or a courtesy. Small talk is asked
again too: a hostile test set showed that a list of dangerous words cannot foresee sarcasm and indirect conditions.
"""
from __future__ import annotations

import re

from app.agents import intent_ideas as ideas
from app.agents import intent_patterns as ip
from app.agents.intent_patterns import _any, gap

_SPLIT = re.compile(r"[👍🙏😊🙂☺️,.!;:।\n…–—]+|\s-+\s|\s(?:because|bcoz|bcz|cause|cuz|since(?!\s+(?:covid|last|the|\d))|as|kyunki|kyonki|kyuki|क्योंकि|ஏன்னா)\s|\s(?:(?:par|lekin|but|पर|लेकिन|ஆனா)\s+)?(?=(?:is\s+baar|this\s+time|इस\s+बार|இந்த\s+(?:தடவை|முறை))\s)")
_LONGEST = 16  # words after the yes; a longer story may hide another wish
_LEFTOVER = 3  # words of a clause that are not part of a known reason ("my", "for sure")


def clauses(t: str) -> list[str]:
    return [c.strip() for c in _SPLIT.split(t) if c and re.search(r"[^\W_]", c)]


# --------------------------------------------------------------- the yes that names its action
NAMES = {
    "rto": _any(r"\b(?:return|cancel|cancellation|wapas|vapas|back)\b", r"वापस|रद्द|कैंसल|रिटर्न|लौटा", r"திருப்பி|ரிட்டர்ன்|கேன்சல்|(?<![\u0B80-\u0BFF])ரத்து|எடுத்துட்டு\s+போ"),
    "prepaid": _any(r"\b(?:link|online|upi|payment)\b", r"लिंक|ऑनलाइन|यूपीआई", r"ஆன்லைனே|லிங்க்|ஆன்லைன்|யுபிஐ|யூபிஐ"),
    "reattempt": _any(r"\b(?:deliver|bring|come|bhej\w*|le\s+aa\w*|aa\s+ja\w*|send\s+(?:it|him|them))\b", r"भेज|ले\s+आ|आ\s+जा", r"கொண்டு|வாங்க|அனுப்பு"),
}
# --------------------------------------------------------------- reasons for exactly this action
def _reasons(*patterns: str) -> re.Pattern:
    """Each reason runs to the end of its last word, so that no word is left half read."""
    return re.compile("|".join(rf"(?:{p})[^\s,.!?;:।]*" for p in patterns))


_WHO_EN = r"(?:i|we|someone|somebody|my\s+(?:[\w-]+\s+){1,2}|the\s+(?:guard|watchman|maid)|(?:mom|dad|mum|mother|father|wife|husband))\s*"
_STAY_HING = r"(?:rahunga|rahungi|rahenge|rahegi|rahega|rahega|hoga|hogi|honge|milunga|milungi|milenge|milega|milegi|hu|hoon|hun|hain|aa\s+ja(?:unga|ungi|enge|ega|egi)|le\s+(?:lunga|lungi|lenge|lega|legi))"
_STAY_HI = r"(?:होंगी|रहेंगी|रहूँगा|रहूंगा|रहूँगी|रहूंगी|रहेंगे|रहेगी|रहेगा|होगा|होगी|होंगे|मिलूँगा|मिलूंगा|मिलूँगी|मिलूंगी|मिलेंगे|मिलेगा|मिलेगी|हूँ|हूं|हैं|आ\s+जा(?:ऊँगा|ऊंगा|ऊँगी|ऊंगी|एँगे|एंगे)|ले\s+(?:लूँगा|लूंगा|लूँगी|लूंगी|लेंगे|लेगा|लेगी))"
_WHO_HING = r"(?:(?:main|mai|hum|mummy|papa|bhai|behen|wife|husband|beta|beti|koi|maa|didi|saas|dadi|dada|nani|padosi)\s+)"
_WHO_HI = r"(?:(?:मैं|हम|मम्मी|पापा|भाई|बहन|पत्नी|पति|बेटा|बेटी|माँ|कोई|दादी|दादा|बहू|चाचा|पड़ोसी|सास|ससुर|भाभी)\s+)"
_WHO_TA = r"(?:அம்மா|அப்பா|அண்ணன்|தம்பி|அக்கா|தங்கச்சி|மனைவி|பையன்|பொண்ணு|யாராவது|பாட்டி|தாத்தா|மாமியார்|மாமனார்|நான்|நாங்க)"
_STOPS = r"(?=\s*(?:[,.!;।]|$))"  # nothing may follow in the same clause
SUPPORTS = {
    "reattempt": _reasons(  # somebody will be there and take it
        # the booking itself, said again: "sahi hai, book kar do". It has to end there: not "book kar do ek cab"
        r"\b(?:please\s+|pls\s+)?(?:book|fix|schedule|lock)\s+(?:it|that|this|(?:that|this|the)\s+(?:slot|time|day|visit|delivery))(?:\s+(?:in|please|then))?" + _STOPS,
        r"\b(?:slot\s+|delivery\s+)?(?:book|fix|schedule|lock)\s+(?:kar\s*(?:do|dijiye|dena|dijiyega|den)|karo|kijiye|karwa\s+do)" + _STOPS,
        r"(?:स्लॉट\s+)?(?:बुक|फिक्स|फ़िक्स|शेड्यूल)\s+(?:कर\s*(?:दो|दीजिए|दीजिये|देना|दें)|करो|कीजिए)" + _STOPS,
        r"(?:புக்|ஃபிக்ஸ்|பிக்ஸ்|ஷெட்யூல்)\s+(?:பண்ணுங்க|பண்ணிடுங்க|பண்ணிருங்க|செய்யுங்க|பண்ணு)" + _STOPS,
        # it is wanted soon
        r"\b(?:i|we)\s+(?:really\s+)?need\s+(?:it|this)\s+(?:urgently|asap|soon|quickly|badly|fast)" + _STOPS + r"|\b(?:it's|it\s+is)\s+urgent" + _STOPS,
        r"\b(?:mujhe\s+|humein\s+)?(?:ye\s+|yeh\s+)?(?:jaldi|urgent|zaroori)\s+(?:se\s+)?(?:chahiye|hai)(?:\s+(?:mujhe|hai))?" + _STOPS, r"(?:मुझे\s+|हमें\s+)?(?:जल्दी|अर्जेंट)\s+(?:चाहिए|है)" + _STOPS, r"(?:எனக்கு\s+)?(?:சீக்கிரம்|அவசரமா)\s+வேணும்" + _STOPS,
        r"\b(?:mummy|mumma|maa|papa|bhai|behen|didi|wife|husband|biwi|padosi|watchman|guard|koi)\s+(?:bhi\s+)?le\s+(?:lengi|lenge|lega|legi)" + _STOPS,
        # what it is needed for until then
        r"\b(?:i've\s+|i\s+have\s+|we've\s+|we\s+have\s+)?been\s+(?:wearing|using|managing|making\s+do|living|waiting|walking)\s+(?:with\s+|without\s+|for\s+|in\s+)?" + gap(4, "nobody|no|not") + r"(?:for\s+)?(?:a|two|three|\d|many|several)?\s*(?:days|weeks?|months?|ages)\b",
        # how to get up to the flat
        r"^(?:please\s+|pls\s+)?(?:tell|inform)\s+the\s+(?:delivery|courier)\s+(?:guy|boy|person|man)(?=\W*$)",
        r"\b(?:the\s+)?lift\s+(?:is\s+|has\s+)?(?:kharab|band|broken|out\s+of\s+order|not\s+working|down)(?:\s+(?:hai|h|down))?(?:\s+(?:bata\s+(?:dena|dijiye)|please\s+tell|tell)\s+(?:the\s+)?(?:delivery|courier)\s+(?:wale|wala|boy|person|guy|man|bhaiya)(?:\s+ko)?)?",
        r"\b(?:it's\s+(?:the\s+|on\s+the\s+)?)?(?:\d|first|second|third|fourth|fifth)(?:st|nd|rd|th)?\s+(?:floor|manzil)\s+(?:tak\s+)?(?:chadhna|chadna|climb\w*|by\s+stairs|seedhi\w*)(?:\s+(?:padega|hoga|hai))?",
        r"लिफ्ट\s+(?:खराब|ख़राब|बंद)\s+(?:है)?|लिफ़्ट\s+(?:खराब|ख़राब|बंद)\s+(?:है)?|லிப்ட்\s+(?:வேலை\s+செய்யல|ரிப்பேர்|இல்ல)",
        # the guard or a neighbour takes it, lets him in, or it may be left there
        r"\b(?:the\s+|our\s+|my\s+)?(?:security\s+(?:guard)?|guard|watchman|neighbou?r|maid|receptionist)\s+(?:will|can|'ll)\s+(?:let\s+(?:him|her|them|you)\s+in|take\s+it|receive\s+it|collect\s+it|sign(?:\s+for\s+it)?)", r"\b(?:guard|watchman|padosi|padosan)\s+(?:bhaiya\s+|ji\s+)?(?:le\s+lega|le\s+legi|le\s+lenge|rakh\s+lega|rakh\s+lenge|andar\s+aane\s+dega)",
        r"(?:गार्ड|चौकीदार|पड़ोसी|पड़ोसन)\s+(?:जी\s+|भैया\s+)?(?:ले\s+(?:लेगा|लेंगे|लेगी)|रख\s+(?:लेगा|लेंगे))", r"(?:செக்யூரிட்டி|வாட்ச்மேன்|பக்கத்து\s+வீட்டுக்காரங்க)\s+(?:வாங்கி\S+|உள்ள\s+விடு\S+)",
        # it is awaited, or needed on that very day
        r"\b(?:been|is|are|am|keeps?)\s+(?:asking|waiting|excited)\s+(?:about|for)\s+(?:it|this|the\s+\w+)(?:\s+(?:every\s+(?:single\s+)?day|all\s+week|for\s+(?:days|weeks|ages)))?(?:\s+(?:lol|haha))?", r"\b(?:it's|it\s+is)\s+(?:my|our)\s+(?:[\w']+\s+){0,2}(?:birthday|anniversary)\s+(?:that|the\s+same)\s+day\b",
        r"\b(?:us|usi)\s+din\s+(?:meri\s+|mera\s+|mere\s+)?(?:\w+\s+(?:ka|ki)\s+)?(?:birthday|janamdin|anniversary)\s+(?:bhi\s+)?hai\b|\b\w+\s+(?:ka|ki)\s+(?:birthday|janamdin)\s+(?:bhi\s+)?hai\s+(?:us|usi)\s+din\b", r"(?:उस|उसी)\s+दिन\s+(?:\S+\s+का\s+)?जन्मदिन\s+(?:भी\s+)?है|(?:\S+\s+का\s+)?जन्मदिन\s+(?:भी\s+)?है\s+(?:उस|उसी)\s+दिन", r"(?:அன்னைக்கு|அன்று|அதே\s+நாள்)\s+(?:தான்\s+)?(?:என்\s+|எங்க\s+)?(?:\S+\s+)?பிறந்தநாள்",
        # the visit is prepared
        r"\b(?:i'll|i\s+will|we'll|we\s+will)\s+(?:keep|tie|lock)\s+(?:up\s+)?(?:the|my|our)\s+dogs?\s+(?:tied(?:\s+up)?|inside|in|away|up)", r"\b(?:chai|chaai|tea)\s+(?:bhi\s+)?(?:pila\w+|bana\w+|ready)(?:\s+(?:aapke|apke)\s+\w+\s+ko)?|चाय\s+(?:भी\s+)?(?:पिला\S+|बना\S+)(?:\s+आपके\s+\S+\s+को)?|(?:டீ|காபி)\s+(?:போட்டு\s+)?(?:தர\S+|வெச்ச\S+|வைக்க\S+)", r"\bi(?:'ll|\s+will)\s+(?:make|have)\s+(?:some\s+)?(?:tea|chai|coffee)\b(?:\s+(?:ready|for\s+(?:him|them|her|the\s+\w+)))*",
        r"(?:பணமும்|பணம்|காசும்|காசு|சில்லறை|சில்லறையும்)\s+(?:எடுத்து\s+)?(?:ரெடி|தயார்)(?:யா|ா)?(?:\s+(?:வச்ச|வெச்ச|வைச்ச|வச்சி|வெச்சி|இருக்)\S*)?", r"\bi(?:'ll|\s+will)\s+(?:have|keep)\s+(?:the\s+)?(?:cash|money|change|exact\s+change)\s+ready\b",
        # not well enough to go out
        r"(?:கால்|முதுகு|உடம்பு)\s+(?:வலி|முடியல|சரியில்ல)\S*(?:\s+அதனால)?\s+வீட்\S+\s+(?:தான்\s+)?(?:இருப்ப|இருக்க)", r"\b(?:pair|pao|kamar|tabiyat)\s+" + gap(3) + r"(?:dard|kharab|plaster)\s+(?:hai\s+)?(?:isliye\s+)?(?:to\s+)?ghar\s+(?:pe|par)\s+(?:hi\s+)?" + _STAY_HING,
        # nowhere else to be
        r"(?:\S+\s+){0,5}(?:कहीं|कहीं\s+भी)\s+(?:नहीं\s+जाना|जाना\s+(?:भी\s+)?नहीं)(?:\s+है)?|\b(?:\w+\s+){0,5}kahin\s+(?:nahi\s+jana|jana\s+(?:bhi\s+)?nahi)(?:\s+hai)?|\bi(?:'m|\s+am)\s+not\s+going\s+anywhere(?:\s+that\s+day)?|(?:எங்கேயும்|எங்கயும்)\s+(?:போகல|போக\s*(?:மாட்ட|வேண்டி))",
        r"(?:அந்த\s+நேரம்|அப்போ|அன்னைக்கு)\s+(?:\S+\s+){0,2}(?:லீவு|லீவ்)\s+(?:போட்டுட்டு|விட்டுட்டு|தான்|எடுத்து\S*)(?:\s+(?:வந்து\S+|வீட்ல\s+இருப்ப))?",
        # a wish for this very visit
        r"\b(?:par|lekin|bas|just|but)?\s*(?:is\s+baar|this\s+time)\s+(?:pakka|zaroor|please|pls|do|for\s+sure)\s+(?:aana|aa\s+jana|aaiye|come|deliver\s+it)(?:\s+(?:for\s+sure|please))?|(?:पर|लेकिन|बस)?\s*इस\s+बार\s+(?:पक्का|ज़रूर|जरूर)\s+(?:आना|आ\s+जाना|आइए|आइएगा)|(?:ஆனா\s+)?இந்த\s+(?:தடவை|முறை)\s+(?:கண்டிப்பா|நிச்சயமா)\s+(?:வாங்க|வந்துடுங்க|வரணும்)",
        _WHO_EN + r"(?:'ll|\s*will|\s*is|\s*am|\s*are|'m|'s|\s*can)\s+(?:definitely\s+|surely\s+|also\s+)?(?:be\s+)?(?:at\s+)?(?:in|home|there|around|available|free|waiting|here|back|receive|take|collect|accept|open|pick)\b",
        r"\b" + _WHO_HING + r"?ghar\s+(?:pe|par|pr)\s+(?:hi\s+)?" + _STAY_HING + r"\b", r"\b" + _WHO_HING + r"(?:ghar\s+(?:pe|par|pr)\s+)?(?:parcel\s+|order\s+)?(?:le\s+(?:lunga|lungi|lenge|lega|legi)|receive\s+kar\s+(?:lunga|lungi|lenge|lega|legi))\b",
        _WHO_HI + r"?घर\s+(?:पर|पे)\s+(?:ही\s+)?" + _STAY_HI, _WHO_HI + r"(?:(?:पार्सल|ऑर्डर|वो|वह)\s+)?ले\s+(?:लूँगा|लूंगा|लूँगी|लूंगी|लेंगे|लेंगी|लेगा|लेगी)", r"(?:तब\s+तक\s+)" + _WHO_HI + gap(2, "नहीं") + r"(?:लौट|वापस)\s+(?:आता|आती|आ)\s*(?:हूँ|हूं|जा\S*)", r"\bवो\s+ले\s+लेंगी",
        r"(?:" + _WHO_TA + r"\s+)?வீட்(?:டுல|டில்|ல|லேயே|டுலயே|டிலேயே)\s*(?:தான்\s+|தானே\s+)?(?:இருப்ப|இருக்கே|இருக்கோ|இருப்பா)", _WHO_TA + r"\s+(?:பார்சல்\s+|வீட்ல\s+)?(?:வாங்கிப்ப|வாங்கிக்கு)",
        r"\b(?:been\s+(?:waiting|asking|looking\s+forward)|(?:is|are|am|'m|'s)\s+(?:waiting|excited|eager))\s+(?:for|about)\s+(?:it|this|the\s+\w+)\b|\b(?:kab\s+se|itne\s+din\s+se|kitne\s+din\s+se)\s+" + gap(2) + r"(?:intezaar|intezar|wait|raah)\b(?:\s+(?:dekh|kar)\s+(?:raha|rahi|rahe)\s+(?:hu|hoon|hun|hain|the|tha|thi))?|कब\s+से\s+(?:राह\s+देख|इंतज़ार\s+कर|इंतजार\s+कर)\s+(?:रहा|रही|रहे)\s+(?:हूँ|हूं|हैं|था|थी)|(?:எத்தனை\s+நாளா|ரொம்ப\s+நாளா)\s+(?:எதிர்பார்த்து|காத்து)\S*(?:\s+இருக்\S+)?", r"\b(?:cash|money|amount|paise|change)\s+(?:bhi\s+)?(?:is\s+)?(?:ready|taiyar|kept)\b(?:\s+(?:rakhe|rakha|rakhunga|rakhungi|rakhenge|hai|hain))*|(?:पैसे|कैश)\s+(?:भी\s+)?(?:तैयार|रेडी)|(?:பணமும்|பணம்|காசு)\s+" + gap(1) + r"(?:ரெடி|வச்சிட்ட|வெச்சிட்ட)", r"\bwork(?:ing)?\s+from\s+home\b", r"\b(?:meri|mera|hamari)?\s*chh?utti\s+hai\b(?:\s+meri)?(?:\s+(?:to|toh)\s+(?:aaram\s+se\s+)?le\s+(?:lunga|lungi|lenge))?|छुट्टी\s+है",
        r"வீட்(?:டுல|டில்|ல)\s+(?:ஆள்|யாராவது|எல்லாரும்)\s+(?:இருப்பா|இருக்கா)"),
    "rto": _reasons(
        r"(?:தப்பா|தவறா|தெரியாம)\s+(?:ஆர்டர்|புக்)\s+(?:பண்ணிட்டேன்|பண்ணிட்டோம்|ஆயிடுச்சு|ஆகிடுச்சு)" + _STOPS, r"(?:வேற\s*(?:ஒன்னு|ஒண்ணு|இடத்துல|கடையில)?)\s+(?:வாங்கிட்டேன்|வாங்கிட்டோம்|வாங்கியாச்சு)" + _STOPS,
        # the customer's own regret
        r"\b(?:i\s+)?should(?:'ve|\s+have)\s+(?:known|noticed|seen|guessed|realised|realized)\b(?:\s+(?:it|that|this))?(?:\s+(?:from|in)\s+the\s+(?:photos?|pictures?|pics?))?", r"\b(?:photo\s+(?:me|mein|se|dekh\s*kar)\s+(?:hi\s+)?)?samajh\s+(?:jana|jaana|lena)\s+(?:chahiye\s+)?tha",
        r"(?:फोटो\s+(?:में|से|देखकर)\s+(?:ही\s+)?)?समझ\s+(?:जाना|लेना)\s+(?:चाहिए\s+)?था", r"(?:போட்டோ(?:லயே|ல|வுலயே)\s+)?(?:புரிஞ்சிருக்கணும்|தெரிஞ்சிருக்கணும்|கவனிச்சிருக்கணும்)",
        r"\b(?:dusra|doosra|naya|dusri|doosri|wahi)\s+(?:wala\s+|wali\s+|waala\s+)?(?:mil|le|mangwa|manga|kharid)\s*(?:gaya|gayi|liya|li|chuka|chuki)(?:\s+(?:hai|hu|hoon))?", r"(?:दूसरा|दूसरी|नया|नई)\s+(?:वाला\s+|वाली\s+)?(?:मिल|ले|मँगा|मंगा|मँगवा|मंगवा|ख़रीद|खरीद)\s+(?:गया|गई|लिया|ली)(?:\s+(?:है|हूँ))?",
        r"(?:வேற|வேறு|இன்னொரு)\s+(?:கடையில|கடைல|இடத்துல|ஒண்ணு|எடத்துல)\s+" + gap(1) + r"(?:வாங்கிட்டேன்|வாங்கிட்டோம்|வாங்கியாச்சு|கிடைச்சிடுச்சு)",
        # the customer is leaving the place
        r"\b(?:i'm|i\s+am|we're|we\s+are|we|i)\s+(?:moving|shifting|relocating|leaving)\s+(?:to|out|abroad|from|away)(?:\s+(?:of\s+)?(?!next|this)\w+)?(?:\s+(?:next|this)\s+(?:week|month))?(?:\s+(?:and\s+)?there's\s+no\s+(?:room|space)(?:\s+in\s+(?:the|our|my)\s+\w+)?)?", r"(?:(?:agle|is)\s+(?:hafte|mahine)\s+)?(?:videsh|bahar|abroad|gaon|dusre\s+sheher|dusri\s+city)\s+(?:shift|ja)\s+(?:ho\s+)?rahe?\s+(?:hain|hu|hoon)", r"(?:(?:अगले|इस)\s+(?:हफ्ते|महीने)\s+)?(?:विदेश|दूसरे\s+शहर)\s+(?:जा|शिफ्ट\s+हो)\s+रह[ेाी]\s+(?:हैं|हूँ|हूं)", r"(?:(?:நாங்க|நான்)\s+)?(?:அடுத்த\s+(?:வாரம்|மாசம்)\s+)?(?:வெளிநாடு|வெளியூர்|வேற\s+ஊருக்கு)\s+(?:கிளம்பு|போற|மாறு|ஷிப்ட்)",
        # the family finds it too expensive or needless
        r"\b(?:waste|wasting)\s+of\s+money\b|\b(?:fizool\w*|fijool\w*)\s*(?:kharch\w*)?|फ़?फ?िज़?ू[लल]\s*ख़?र्च\S*(?:\s+पर)?|(?:தேவையில்லாத|வீண்)\s+செலவு\S*", r"\b(?:papa|mummy|wife|biwi|husband|pati)\s+(?:ne\s+)?(?:daant|dant|gussa)\w*\s+" + gap(4) + r"(?:fizool|fijool|kharch)\w*(?:\s+(?:pe|par))?", r"(?:बीवी|पत्नी|पापा|मम्मी|पति)\s+(?:ने\s+)?(?:डाँट|डांट|गुस्सा)\S*\s+" + gap(4) + r"(?:फ़|फ)[^\s]*(?:ज़|ज)ूल\S*(?:\s+पर)?", r"(?:அப்பா|அம்மா|மனைவி|வீட்டுக்காரர்)\s+திட்டு\S*\s+" + gap(2) + r"செலவு\S*",
        # nobody uses it now
        r"\b(?:gym|class|classes|course|coaching|office|job|school|college)\s+(?:jaana\s+|jana\s+)?(?:hi\s+)?(?:chhod|chod)\s+(?:diya|di)(?:\s+(?:hai|maine))*|\b(?:i|he|she)\s+(?:quit|left|stopped)\s+(?:the\s+|going\s+to\s+(?:the\s+)?)?(?:gym|class|course|job|school|college)\b|(?:जिम|क्लास|कोर्स|नौकरी|स्कूल)\s+(?:जाना\s+)?(?:ही\s+)?छोड़\s+(?:दिया|दी)(?:\s+है)?|\b(?:zid|jid)\s+(?:chhod|chod)\s+(?:di|diya)(?:\s+hai)?|ज़?ज?िद\s+छोड़\s+दी(?:\s+है)?",
        r"(?:भाई|बहन|पति|पत्नी|पापा|मम्मी|दोस्त|बेटे|बेटी)\s+ने\s+" + gap(3, "नहीं|कहा|बोला") + r"(?:दिला|ला|दे|खरीद)\s+(?:दिया|दी|लिया|ली)(?:\s+है)?|\b(?:bhai|behen|husband|wife|papa|mummy|dost|bete|beti)\s+ne\s+" + gap(3, "nahi|kaha|bola") + r"(?:dila|la|de|kharid)\s+(?:diya|di|liya|li)(?:\s+hai)?",
        r"\b(?:\w+\s+)?(?:size\s+)?(?:chhot[aie]|bad[aie]|tight|loose)\s+(?:padeg[ai]|padega)(?:\s+(?:weight|wajan|vajan)\s+badh\s+(?:gaya|gya)(?:\s+(?:hai|mera))*)?(?:\s+(?:lol|haha))?", r"(?:साइज़|साइज)\s+" + gap(3, "नहीं|दूसर") + r"(?:छोटा|बड़ा|गलत|ग़लत)\s+(?:मंगवा|मँगवा|मंगा|मँगा|ऑर्डर\s+कर)\s+(?:लिया|दिया)(?:\s+(?:था|है))?|\bsize\s+" + gap(3, "nahi|dusr") + r"(?:chhota|chota|bada|galat)\s+(?:mangwa|manga|order\s+kar)\s+(?:liya|diya)(?:\s+(?:tha|hai))?",
        ideas.BOUGHT_ELSEWHERE.pattern, ideas.ORDERED_BY_MISTAKE.pattern, ideas.NO_USE_NOW.pattern,
        # it does not please or does not fit
        r"\b(?:colou?r|size|fit|fabric|quality|design|model|rang|kapda)\s+" + gap(3) + r"(?:wrong|bad|small|big|tight|loose|off|different|nahi|galat|chhot[ai]|bad[ai]|kharab)\b|\b(?:didn't|don't|did\s+not|do\s+not)\s+(?:really\s+)?like\b|\b(?:chhot[aie]|tight|loose)\s+(?:padeg[ai]|hai|ho|pad)|\bpasand\s+nahi\b", r"(?:रंग|साइज़|साइज|कपड़ा|डिज़ाइन)\s+" + gap(2) + r"(?:नहीं|गलत|छोट|बड़|खराब)|पसंद\s+नहीं(?:\s+(?:आया|आई|है))?(?:\s+था)?", r"(?:கலர்|சைஸ்|டிசைன்|துணி)\S*\s+" + gap(1) + r"(?:பிடிக்கல|சரியில்ல|சின்ன|பெரிசு)|பிடிக்கல(?:ை)?",
        r"\b(?:got|have|has|had|bought|gifted)\s+" + gap(1) + r"(?:one|two|another|the\s+same)\b|வீட்\S*\s+" + gap(1) + r"(?:ஒண்ணு|ஒன்னு|ரெண்டு)\s+இருக்கு|\b(?:moving|shifting|relocating|leaving)\s+(?:to|out|abroad|from)\b",
        r"\b(?:gifted|gave)\s+me\s+(?:the\s+same|one|another)|\bpehle\s+se\s+" + gap(2) + r"(?:hai|hain|pad[ae])|पहले\s+से\s+" + gap(2) + r"(?:है|हैं|पड़)|ஏற்கனவே\s+" + gap(2) + r"(?:இருக்கு|வாங்கி)",
        r"घर\s+(?:में|पर)\s+(?:पहले\s+से\s+)?(?:एक|दो)\s+(?:और\s+)?(?:रखा|रखी|रखे|पड़ा|पड़ी|पड़े)?\s*(?:है|हैं)|\bghar\s+(?:me|mein|pe)\s+(?:ek|do)\s+(?:aur\s+)?(?:rakh[aie]|pad[aie])?\s*(?:hai|hain)\b"),
    "prepaid": _reasons(
        r"\b(?:i\s+have\s+|there's\s+|there\s+is\s+)?no\s+cash(?:\s+(?:at\s+home|with\s+me|on\s+me|here|in\s+hand))?(?:\s+(?:right\s+now|now|today))?" + _STOPS,
        r"\b(?:gpay|google\s+pay|phonepe|paytm|upi|online|card)\s+(?:works|is\s+(?:fine|ok|okay|easier|better|good))(?:\s+for\s+me)?" + _STOPS,
        r"\b(?:abhi|turant|abhi\s+ke\s+abhi)\s+(?:pay|payment)\s+(?:kar\s*(?:ta|ti|te)|kar\s+(?:deta|deti|dete|raha|rahi|rahe))\s+(?:hu|hoon|hun|hain)" + _STOPS,
        # no way to get cash, said as a question
        r"\b(?:(?:main|mai|hum)\s+)?(?:to\s+|toh\s+)?(?:cash|note|paise)\s+kahan?\s+se\s+(?:la\w*|milega|milenge|aayega|aayenge)(?:\s+(?:hu|hoon))?", r"(?:कैश|नकद|नोट)\s+कहा(?:ँ|ं)\s+से\s+(?:लाऊँ|लाऊं|लाऊँगा|लाऊंगा|लाऊँगी|लाऊंगी|लाएँगे|लाएंगे|मिलेगा|आएगा)",
        r"\bwhere\s+(?:would|will|do|can)\s+i\s+(?:even\s+)?(?:get|find)\s+(?:the\s+)?cash(?:\s+(?:from|here|now))?", r"(?:கேஷ்|கேஷுக்கு)\s+(?:எங்க|எங்கே)\s+(?:போவேன்|போறது|இருந்து\s+வரும்)",
        r"\b(?:main\s+|mai\s+)?(?:to\s+|toh\s+)?hostel\s+(?:me|mein|main)\s+(?:hu|hoon|hun|rehta\s+hu|rehti\s+hu)", r"\bi(?:'m|\s+am)\s+in\s+(?:a|the)\s+hostel\b",
        # everybody pays that way
        r"\b(?:nowadays\s+|these\s+days\s+)?(?:everyone|everybody|even\s+the\s+\w+(?:\s+\w+)?)\s+(?:takes|accepts|uses|has)\s+(?:upi|gpay|online)(?:\s+(?:nowadays|these\s+days|now))?", r"\b(?:aajkal\s+|aaj\s+kal\s+)(?:to\s+)?" + gap(3, "nahi|mat|koi") + r"(?:upi|online)\s+(?:leta|lete|chalta|chalti|karte)\s+(?:hai|hain)",
        r"(?:आजकल|आज\s+कल)\s+(?:तो\s+)?" + gap(4, "नहीं|कोई") + r"(?:यूपीआई|ऑनलाइन)\s+(?:लेता|लेते|चलता|करते)\s+(?:है|हैं)(?:\s+तो\s+आप\s+क्यों\s+नहीं)?", r"(?:இப்பல்லாம்|இப்போல்லாம்)\s+" + gap(3, "இல்ல") + r"(?:யுபிஐ|ஜிபே|ஆன்லைன்)\s*(?:தான்|வாங்கறாங்க|வாங்குறாங்க)",
        r"\b(?:i|we)\s+(?:don't|do\s+not)\s+(?:have|keep)\s+(?:any\s+|the\s+|exact\s+)?(?:change|cash)(?:\s+(?:for\s+(?:cash|it)|anyway|right\s+now|now|at\s+home|with\s+me|on\s+me))*", r"\b(?:so\s+)?(?:online|upi)\s+is\s+(?:better|easier|best|simpler|fine)(?:\s+(?:for\s+me|anyway))?",
        r"\b(?:mere\s+paas\s+|abhi\s+|ghar\s+(?:pe|me)\s+)*cash\s+nahi\s+(?:hai|rakhta|rakhti)(?:\s+(?:abhi|mere\s+paas))?", r"(?:मेरे\s+पास\s+|अभी\s+|घर\s+में\s+)*(?:कैश|नकद)\s+नहीं\s+(?:है|रखता|रखती)(?:\s+अभी)?", r"(?:இப்போ\s+|இப்ப\s+|கையில\s+)*கேஷ்\s+(?:இப்போ\s+|இப்ப\s+|கையில\s+)*(?:இல்ல|இல்லை)(?=[\s,.!]|$)",
        r"\bi(?:'ll|\s+will)\s+pay\s+(?:it\s+)?(?:this\s+(?:evening|afternoon|morning)|tonight|by\s+(?:evening|tonight)|in\s+the\s+evening)", r"(?:आज\s+)?(?:शाम|रात|दोपहर)\s+तक\s+(?:पेमेंट\s+|पे\s+|भुगतान\s+)?कर\s+(?:दूँगा|दूंगा|दूँगी|दूंगी|देंगे)", r"\b(?:aaj\s+)?(?:shaam|raat|dopahar)\s+tak\s+(?:pay|payment)\s+kar\s*(?:dunga|dungi|denge)",
        r"(?:சாயங்காலத்துக்குள்ள|நைட்டுக்குள்ள|இன்னைக்கே)\s+(?:பே\s+பண்ணிடறேன்|பே\s+பண்றேன்|கட்டிடறேன்|கட்டிடுறேன்)",
        # no cash is kept, or none is at hand
        r"\b(?:i\s+)?(?:haven't|have\s+not|don't|do\s+not|never|hardly)\s+(?:even\s+)?(?:touch(?:ed)?|use[d]?|carry|keep|kept|handle[d]?)\s+(?:any\s+)?cash(?:\s+(?:since\s+\w+|these\s+days|anymore|any\s+more|at\s+home|for\s+\w+))?(?:\s+(?:lol|haha))?", r"\b(?:main\s+)?(?:to\s+|toh\s+)?(?:hostel|pg)\s+(?:me|mein)\s+(?:hu|hoon|rehta\s+hu|rehti\s+hu)\b", r"\bcash\s+(?:kahan|kaha)\s+se\s+(?:laung[ai]|launga|laungi|layenge|dung[ai])|\bcash\s+(?:hi\s+)?(?:nahi\s+)?(?:rakhta|rakhti|rakhte)\s+(?:hi\s+)?(?:nahi)?(?:\s+(?:hu|hoon|hain))?|(?:कैश|नकद)\s+(?:कहाँ|कहां)\s+से\s+ला\S+",
        # the phone is set up for it
        r"\bmy\s+\w+\s+(?:set\s+up|installed|taught\s+me|showed\s+me)\s+(?:how\s+to\s+(?:use\s+)?)?(?:upi|gpay|google\s+pay|phonepe|paytm|online\s+payment)(?:\s+for\s+me)?(?:\s+(?:last\s+\w+|yesterday|today|recently))?", r"\blet\s+me\s+finally\s+(?:use|try)\s+it(?:\s+(?:finally|now))?", r"\b(?:bete|beti|pote|poti|bhai|\w+)\s+ne\s+(?:upi|gpay|phonepe|paytm|online)\s+" + gap(2, "nahi") + r"(?:sikha|sikhaya|chalu|install|set)\w*(?:\s+(?:kar\s+)?(?:diya|di|hai))*|(?:बेटे|बेटी|पोते|पोती|भाई)\s+ने\s+" + gap(3, "नहीं") + r"(?:सिखा|चालू|सेट)\S*(?:\s+(?:कर\s+)?(?:दिया|दी|है))*", r"(?:பேத்தி|பேரன்|பையன்|பொண்ணு|தம்பி)\s+(?:சொல்லி|கத்து)\s*(?:குடுத்|கொடுத்)\S*(?:\s+(?:போன்ல|போனில்)\s+(?:பணம்\s+)?(?:அனுப்ப|கட்ட))?",
        # where the link goes, and paying soon after it
        r"\b(?:send\s+(?:it|the\s+link)\s+|link\s+)?(?:on|to|at)\s+(?:this|the)\s+(?:same\s+)?(?:number|chat|whatsapp)\b", r"\b(?:i'll|i\s+will|will)\s+pay\s+(?:right\s+|just\s+)?(?:after\s+(?:lunch|dinner|breakfast|work)|in\s+(?:a|an|\d+)\s+(?:few\s+)?(?:hour|minutes?|mins?))\b", r"\b(?:office|bus|train|metro|class)\s+se\s+(?:nikal|utar|nikl)\w*\s+(?:ke|kar|hi|te\s+hi)?\s*(?:hi\s+)?(?:turant\s+)?(?:pay\s+)?(?:kar|de)\s+(?:dunga|dungi|denge|deta|deti)(?:\s+(?:hu|hoon))?", r"(?:இறங்கின|வெளிய\s+வந்த|வீட்டுக்கு\s+போன)(?:தும்|வுடனே)\s+(?:பே\s+பண்|கட்டி|கட்டு)",
        # change and cash machines
        r"சில்லறை\s+(?:தேடு\S*\s+)?(?:வேலை|தொல்லை|பிரச்சனை|தேட)\s*(?:மிச்சம்|இல்ல\S*|வேண்டாம்)", r"(?:atm|bank)\s+(?:is\s+)?\d+\s*(?:km|kms|kilomet\w+)\s+(?:from\s+here|away|door|dur)|\b(?:the\s+)?bank\s+is\s+\d+\s*km\s+(?:from\s+here|away)|(?:एटीएम|बैंक)\s+(?:बहुत\s+|काफी\s+)?दूर\s+(?:है|पड़ता\s+है)(?:\s+(?:हमारे|मेरे)\s+(?:यहाँ|यहां|घर)\s+से)?", r"\b(?:credit\s+)?(?:card\s+)?(?:ke\s+)?(?:points|cashback|rewards?)\s+(?:bhi\s+)?(?:mil\s+(?:jayenge|jayega|jaenge)|milenge|milega)(?:\s+mujhe)?", r"\bthat\s+would\s+be\s+(?:a\s+)?(?:big\s+|great\s+|huge\s+)?(?:relief|help)(?:\s+actually)?",
        # cash is a nuisance, the phone is easier
        r"\b(?:atm|bank)\s+" + gap(5) + r"(?:far|away|line|queue|khali|empty|door|dur|closed|band)\b(?:\s+(?:me|mein)\s+kaun\s+\w+)?|(?:एटीएम|बैंक)\s+" + gap(3) + r"(?:दूर|बंद|खाली|लाइन)|(?:ஏடிஎம்|பேங்க்)\s+" + gap(5) + r"(?:காலி|தூரம்|மூடி)", r"\b(?:chhutt\w*|chutt\w*|khull\w*|cash|change)\s+(?:paison\s+)?(?:ka|ki|ke)?\s*(?:jhanjhat|jhanjat|tension|chakkar)\s+(?:khatam|nahi)|(?:खुल्ले|छुट्टे|कैश|नकद)\s+(?:पैसों\s+)?(?:का|की|के)?\s*(?:झंझट|टेंशन|चक्कर)\s+(?:ख़त्म|खत्म|नहीं)",
        r"\b(?:easier|simpler|more\s+convenient)\s+for\s+(?:me|us)\b(?:\s+anyway)?",
        r"\b(?:points|cashback|rewards?)\s+" + gap(3) + r"(?:mil|get|earn)", r"\b(?:i|we|my\s+\w+)(?:'ll|\s+will|\s+can)\s+(?:pay|do|clear|settle|transfer|complete)\b", r"\b(?:abhi|turant|main|mai|beta|beti|bhai|papa|husband|wife)\s+" + gap(4, "nahi") + r"(?:kar|de|bhar|daal|bhej)\s*(?:dunga|dungi|denge|dega|degi|deta|deti)\b",
                    r"(?:अभी|तुरंत|मैं|बेटा|बेटी|भाई|पापा|पति|पत्नी)\s+" + gap(4, "नहीं") + r"(?:कर|दे|भर|डाल|भेज)\s+(?:दूँगा|दूंगा|दूँगी|दूंगी|देंगे|देगा|देगी|देता|देती)", r"(?:இப்பவே|உடனே|நான்|பையன்|பொண்ணு|தம்பி|அண்ணன்)\S*\s+" + gap(3) + r"(?:கட்டுவ|கட்டிடு|கட்டுற|கட்டற|அனுப்பிடு|அனுப்புவ|பண்ணிடு|பண்ணுவ)"),
}
# --------------------------------------------------------------- anything that may take the yes back
TAKES_BACK = _any(
    # another place or another person is another request: "yes, bring it, to my office"
    r"\b(?:to|at|in|into|near)\s+(?:my|the|our|his|her|their|a|an)\b|\b(?:office|shop|hostel|clinic|college|school|address|village|city|gaon|dukaan|dukan|daftar|pata)\b", r"(?:ऑफिस|ऑफ़िस|दफ्तर|दफ़्तर|दुकान|हॉस्टल|कॉलेज|स्कूल|गाँव|गांव|पता|पते|शहर)(?=[\s,.!।]|$)", r"(?:ஆபீஸ்|ஆபிஸ்|அலுவலக|கடைக்கு|ஹாஸ்டல்|காலேஜ்|ஸ்கூல்|ஊருக்கு|முகவரி|அட்ரஸ்)",
    r"\b(?:not|never|no|none|nobody|nothing|nope|nor|without|cannot|nahi|nahin|mat|na|bina)\b|n't\b", r"नहीं|नही|मत(?=\s|$)|(?<!\S)ना?(?=\s|$)|बिना", r"இல்ல|வேண்டாம்|வேணாம்|முடியாது|மாட்ட|கூடாது|ாதீங்க|ாதீர்|ாதே|கிடையாது|தெரியல|தெரியாது|\S(?:ல|லை)(?=\s*$)",
    r"\b(?:but|if|unless|until|till|after|before|once|when|while|whenever|provided|except|only|otherwise|else|or|though|although|however|still|yet|first|later|soon|then|instead|assuming|depends?|subject)\b",
    r"\b(?:wait|hold|stop|pause|ruk\w*|thahr\w*|maybe|perhaps|probably|might|may|should|could|would|think|thought|guess|hope|wonder|suppose|doubt|check|ask\w*|decide|confirm\w*|discuss|see)\b",
    r"\b(?:said|says|say|told|tell|asked|heard|wrote|called|joking|kidding|jk|lol|lmao|haha\w*|mazaak|mazak|bol\w*|kah[aei]\w*|keh\w*|bata\w*|sun\w*|puch\w*|pooch\w*|soch\w*)\b",
    r"\b(?:who|what|why|how|where|which|kya|kyu\w*|kyo\w*|kaun|kab|kahan?|kaise|kitn\w*|kis\w*|konsa|kaunsa)\b", r"\b(?:other|another|different|wrong|galat|dusr\w*|doosr\w*|alag|change|badal\w*|refund|discount|free|frauds?|scams?|liars?|cheats?|like\s+that|money|paise|paisa|cash|fake|fraud|scam)\b",
    r"\b(?:lekin|magar|par(?=\s+(?:abhi|main|mai|ye|agar))|agar|jab|jaise\s+hi|tab|pehle|baad|phir|fir|warna|varna|sirf|shayad|ya|abhi\s+(?:to|toh)|chahe|jabki)\b",
    r"लेकिन|मगर|अगर|जब|तब|पहले|बाद|फिर|वरना|सिर्फ|शायद|(?<!\S)या(?=\s)|रुक|ठहर|सोच|पूछ|बोल|कह|बता|मज़ाक|मजाक|क्या|क्यों|कौन|(?<!\S)कब|कहाँ|कहां|कैसे|कितन|किस|दूसर|गलत|ग़लत|अलग|पैस|रिफंड|छूट|फर्जी|धोखा",
    r"ஆனா|ஒருவேளை|அப்புறம்|பிறகு|முன்னாடி|முதல்ல|மட்டும்|யோசி|கேட்டு|கேளு|சொன்ன|சொல்|பொறு|இருங்க|நில்லு|வேற|தப்ப|ஏன்|என்ன|யார|எப்ப|எங்க|எப்படி|எவ்வளவு|எவ்ளோ|எந்த|அல்லது|பணம்|காசு|தள்ளுபடி|மோசடி|\S(?:ால்|ச்சா|ட்டா|ந்தா|ன்னா|டுனா)(?=\s|$)",
    r"\b(?:next|week|weekend|month|agle|hafte|mahine|kal|parso)\b|अगले|हफ्ते|महीने|(?<!\S)कल(?=\s|$)|நாளை|அடுத்த|வாரம்|சும்மா",
    r"[?？👎❌🚫✋🤔😡🤬😠🙄🤷😂🤣]", r"\d{3,}",
)


_COURTESY = _any(r"\b(?:i'm|i\s+am|we're|we\s+are)\s+(?:very\s+|absolutely\s+|totally\s+|completely\s+|100\s*%?\s+)?(?:sure|certain|positive)" + _STOPS + r"|(?:^|(?<=[,.!;]))\s*positive" + _STOPS, r"\bthat(?:'ll|\s+will)\s+do" + _STOPS, r"\bi(?:'ve|\s+have)?\s+(?:already\s+)?thought\s+(?:about\s+it|it\s+over|it\s+through)\b", r"\b(?:maine\s+|humne\s+)?soch\s+(?:liya|li)(?:\s+(?:hai|hu))?\b", r"(?:मैंने\s+|हमने\s+)?सोच\s+(?:लिया|ली)(?:\s+है)?(?=[\s,.!।]|$)", r"(?:நல்லா\s+)?(?:யோசிச்சேன்|யோசிச்சிட்டேன்|யோசிச்சுட்டேன்|யோசிச்சாச்சு|யோசிச்சோம்)(?![\u0B80-\u0BFF])",
                 r"\b(?:many\s+)?(?:thanks|thank\s+you|thx)\s+(?:(?:so|very)\s+much\s+)?for\s+(?:checking|asking|confirming|(?:the|your|all\s+the|all\s+your)\s+(?:quick\s+|prompt\s+|kind\s+)?(?:help|reply|response|update|support|message|reminder))\b|\bappreciate\s+(?:it|that|the\s+(?:help|update))\b|\bmuch\s+appreciated\b",
                 r"(?:आपका|आपकी|बहुत(?:-|\s+)?(?:बहुत)?)\s+(?:बहुत\s+)?(?:धन्यवाद|शुक्रिया|आभार)|(?:मदद|बताने|पूछने)\s+के\s+लिए\s+(?:धन्यवाद|शुक्रिया)|\b(?:aapka|bahut|bohot)\s+(?:bahut\s+)?(?:shukriya|dhanyavaad|dhanyavad|thanks)\b|\bdhanyavad\b", r"(?:ரொம்ப\s+|மிக்க\s+|உதவிக்கு\s+)*(?:நன்றி|தேங்க்ஸ்|தேங்க்யூ)\S*",
                 r"\b(?:waise|btw|by\s+the\s+way)\s+(?:aapki\s+|apki\s+|your\s+)?service\s+(?:is\s+|bahut\s+|very\s+)*(?:achi|acchi|good|nice|badhiya)(?:\s+(?:lagi|hai))?", r"(?<!\S)(?:அதனால|உங்களுக்கு|इसलिए|isliye|yaar|यार)(?=\s|$)", r"\bthat\s+day\b|\banyways?\b|\bus\s+din\b", r"तकलीफ़?\s+(?:हुई|दी)(?:\s+(?:है|आपको))?|சிரமம்\s+(?:குடுத்த|கொடுத்த)\S*", r"\bfunny\s+coincidence\b|\bfinally\b", r"\b(?:sorry|apologies)(?:\s+(?:for|about)\s+(?:the|your|all)?\s*(?:trouble|inconvenience|bother|confusion))?(?:\s+(?:to|of)\s+(?:you|your\s+\w+(?:\s+(?:person|boy|guy|man))?))?|\bthanks?(?:\s+you)?(?:\s+(?:so|very)\s+much)?\b|\bthat's\s+what\s+i\s+want(?:ed)?\b",
                 r"\b(?:maaf|maafi|sorry)\s*(?:kijiye|karna|chahta\s+hoon)?\b|\b(?:dhanyavaad|shukriya)\b|माफ़?\s*(?:कीजिए|करना)|धन्यवाद|शुक्रिया", r"மன்னிக்க\S*|நன்றி")


def without_courtesy(t: str) -> str:
    return _COURTESY.sub(" ", t)


def without_payment_on_arrival(t: str) -> str:
    return _PAYS_ON_ARRIVAL.sub(" ", t)


def without_reasons(t: str, proposal: str) -> str:
    if proposal == "prepaid":
        t = _PAYS_ON_ARRIVAL.sub(" ", t)
    return _COURTESY.sub(" ", SUPPORTS[proposal].sub(" ", t)) if proposal in SUPPORTS else t


_PAYS_ON_ARRIVAL = _any(
    r"\bi(?:'m|\s+am)\s+(?:on|in)\s+(?:the|a|my)\s+(?:bus|train|metro|auto|cab|office)\W+(?:and\s+)?(?:i'll|i\s+will)\s+pay\s+(?:it\s+)?(?:when|once|as\s+soon\s+as|after)\s+i\s+(?:get\s+(?:off|down|home)|reach(?:\s+home)?|am\s+home)\b",
    r"\b(?:main\s+)?(?:bus|train|metro|auto|office)\s+(?:me|mein|main)\s+(?:hu|hoon|hun)\W+(?:utar\s*(?:kar|ke|te\s+hi)|ghar\s+(?:pahunch|jaa?)\s*(?:kar|ke|te\s+hi)|pahunchte\s+hi)\s+(?:pay|payment)\s+kar\s*(?:dunga|dungi|deta\s+hu|deti\s+hu|denge)",
    r"(?:मैं\s+)?(?:बस|ट्रेन|मेट्रो|ऑटो|ऑफिस)\s+में\s+(?:हूँ|हूं)[\s,.।]+(?:उतरकर|उतरते\s+ही|घर\s+(?:पहुँचकर|पहुंचकर|जाकर)|पहुँचते\s+ही|पहुंचते\s+ही)\s+(?:पे|पेमेंट)\s+कर\s+(?:दूँगा|दूंगा|दूँगी|दूंगी|देता\s+हूँ|देती\s+हूँ)",
    r"(?:நான்\s+)?(?:பஸ்ல|பஸ்|ட்ரெயின்ல|ரயில்ல|மெட்ரோல|ஆட்டோல|ஆபீஸ்ல)\s+இருக்கேன்[\s,.]+(?:இறங்கினதும்|இறங்கிட்டு|வீட்டுக்கு\s+(?:போனதும்|வந்ததும்)|போனதும்)\s+(?:பே\s+பண்றேன்|பே\s+பண்ணிடறேன்|பே\s+பண்ணிடுறேன்|கட்டறேன்|கட்டிடறேன்|கட்டுறேன்)(?![\u0B80-\u0BFF])")


def agrees_then_explains(t: str, proposal: str, strict_yes, wishes) -> bool:
    """`strict_yes(clause)` is the strict check of consent.py for one clause, `wishes(text)` finds another request."""
    parts = clauses(t)
    if len(parts) < 2 or proposal not in NAMES or re.search("[?？؟]", t):
        return False
    if not strict_yes(parts[0]) and strict_yes(parts[-1]) and len(parts) > 1:
        parts = [parts[-1], *parts[:-1]]  # "the bank is far from here. Yes."
    n = 0
    while n < len(parts) and strict_yes(", ".join(parts[: n + 1])):
        n += 1
    # an instruction to do the very thing may also follow the reason: "ok, I am on the bus, send the link"
    rest = [c for c in parts[n:] if not (NAMES[proposal].search(c) and strict_yes(f"{parts[0]}, {c}"))]
    if n == 0 or (not rest and n == len(parts)) or sum(len(c.split()) for c in rest) > _LONGEST:
        return False
    # "the colour does not please me" contains a negation that takes nothing back: read what is left without the reason
    left = [without_reasons(c, proposal) for c in rest]
    if any(l.split() == c.split() or len(re.findall(r"[^\W_]+", l)) > _LEFTOVER for l, c in zip(left, rest)):
        return False  # a clause that is no known reason, or says more than the reason
    if TAKES_BACK.search(" , ".join(left)) or wishes(". ".join(left)):
        return False
    return not any(NAMES[o].search(l) for l in left for o in NAMES if o != proposal)


_NO = r"\b(?:not|never|no|nahi|mat|na|who|when|kab|kyu\w*|why)\b|n't\b|नहीं|मत|(?<!\S)न(?=\s)|कब|क्यों|வேண்டாம்|வேணாம்|கூடாது|ாதீங்க|ாதே|எப்ப|ஏன்|இல்ல"
# --------------------------------------------------------------- the proposal itself is turned down
_NEVER_SAID = _any(r"\b(?:who|when)\s+(?:said|asked|told|decided|did\s+i)\b|\bi\s+(?:never|didn't|did\s+not)\s+(?:say|said|ask\w*|agree\w*|tell|told|want)\b", r"\b(?:maine|mene|humne)\s+" + gap(2) + r"(?:kab|nahi)\s+" + gap(1) + r"(?:bola|kaha|boli|kahi|manga|maanga)|\bkisne\s+(?:bola|kaha)\b",
                   r"(?:मैंने|मैने|हमने)\s+" + gap(3) + r"(?:कब|नहीं)\s+" + gap(1) + r"(?:बोला|कहा|बोली|माँगा|मांगा)|किसने\s+(?:बोला|कहा)", r"(?:நான்\s+)?" + gap(1) + r"(?:எப்ப|எப்போ)\s+சொன்னேன்|(?:நான்|நாங்க)\s+" + gap(2) + r"சொல்ல(?:வே)?\s*(?:இல்ல|வில்ல)|யார்\s+சொன்ன")
_REJECTS = {
    "rto": _any(r"\b(?:don't|do\s+not|never|please\s+don't)\s+(?:send|return|cancel|ship|take)\b", r"\b(?:wapas|return|cancel|bhej\w*)\s+" + gap(1) + r"(?:mat|nahi|na)\b|\b(?:mat|na)\s+(?:bhej|kar|lauta)\w*", r"(?:वापस|रिटर्न|कैंसल|रद्द|भेज\S*)\s+" + gap(1) + r"(?:मत|नहीं|न)(?=\s|$)|(?:मत|न)\s+(?:भेज|कर|लौटा)",
                r"(?:அனுப்ப|ரிட்டர்ன்|கேன்சல்|ரத்து|திருப்ப)\S*\s*" + gap(1) + r"(?:வேண்டாம்|வேணாம்|கூடாது|ாதீங்க)|(?:அனுப்ப|பண்ண)\S*ாதீங்க|^\W*கூடாது"),
    "reattempt": _any(r"\b(?:that|this)\s+(?:day|time|slot|date)\s+" + gap(1) + r"(?:won't|doesn't|does\s+not|is\s+not|isn't|not|is\s+(?:bad|no\s+good))|\b(?:not|can't|cannot|won't)\s+" + gap(4) + r"(?:that|then|on\s+that)\b(?:\s+(?:day|time))?", r"\b(?:us|usi|uss)\s+(?:din|time|samay|waqt)\s+" + gap(4) + r"nahi\b", r"उस\s+(?:दिन|समय|वक़्त|वक्त)\s+" + gap(4) + r"नहीं",
                      r"(?:அன்னைக்கு|அந்த\s+(?:நாள்|நேரம்|டைம்)|அப்போ|அப்ப)\S*\s+" + gap(3) + r"(?:முடியாது|வேண்டாம்|வேணாம்|இருக்க\s*மாட்ட|வராதீங்க|இல்ல)", r"\bus\s+(?:din|time)\s+(?:to|toh)\s+" + gap(2) + r"(?:hoti|hota|rehti|rehta)\b", r"\b(?:don't|do\s+not)\s+(?:come|send|bring|deliver)\b"),
    "prepaid": _any(r"(?:வந்ததும்|வந்தவுடன்|வந்தப்புறம்)\s+" + gap(1) + r"(?:பணமா|காசா|கேஷா|கையில|தர|குடு|கொடு)|(?:பணமா|காசா|கேஷா)(?:வே)?\s+(?:தர|குடு|கொடு)", r"\b(?:cash|naqad)\s+" + gap(2, "nahi") + r"(?:dunga|dungi|denge)\b|\bi(?:'ll|\s+will)\s+(?:pay|give)\s+" + gap(1) + r"cash\b|(?:कैश|नकद)\s+" + gap(2, "नहीं") + r"(?:दूँगा|दूंगा|दूँगी|दूंगी|देंगे)", ideas.CASH_ONLY.pattern, ideas.ONLINE_NOT.pattern, r"\b(?:at|on)\s+(?:the|my)\s+(?:door|doorstep|gate)\b|\b(?:darwaz[ae]|haath|hath|gate)\s+(?:pe|par|me|mein)\s+(?:hi\s+)?(?:dunga|dungi|denge|de)|(?:हाथ|दरवाज़े|दरवाजे)\s+(?:में|पर)\s+(?:ही\s+)?(?:दूँगा|दूंगा|दूँगी|दूंगी|देंगे)|கையில(?:யே|ேயே)?\s+(?:குடு|கொடு|தர)", r"\b(?:link|upi|online)\s+" + gap(3) + r"(?:zarurat|bharosa)\s+nahi|(?:लिंक|ऑनलाइन)\s+" + gap(3) + r"(?:ज़रूरत|जरूरत|भरोसा)\s+नहीं|\b(?:don't|do\s+not)\s+trust\b", r"\b(?:i'd|i\s+would)\s+rather\s+not\b", r"\b(?:pay|paying|paid)\s+" + gap(3) + r"(?:when|once|after|on)\s+" + gap(3) + r"(?:box|parcel|it|hands?|delivery|delivered|see|door|arrives?)\b",
                    r"\b(?:parcel|saman|samaan|order|haath|hath)\s+" + gap(3) + r"(?:dekh|mil|aa)\w*\s+" + gap(2) + r"(?:baad|tab|tabhi|hi)\b", r"(?:पार्सल|सामान|ऑर्डर|हाथ)\s+" + gap(3) + r"(?:देख|मिल|आ)\S*\s+" + gap(2) + r"(?:बाद|तब|तभी|ही)", r"(?:பார்சல்|பொருள்|கையில|கைக்கு)\S*\s+" + gap(2) + r"(?:வந்த|பார்த்|கிடைச்ச)\S*\s+" + gap(1) + r"(?:தான்|அப்புறம்|பிறகு)",
                    r"\blink\s+" + gap(1) + r"(?:mat|nahi)\b|\bdon't\s+send\b", r"लिंक\s+" + gap(1) + r"(?:मत|नहीं)", r"லிங்க்\S*\s+" + gap(1) + r"(?:வேண்டாம்|வேணாம்|அனுப்பாத)"),
}


def rejects(t: str, proposal: str) -> bool:
    """The proposed action is turned down. Only the action on the table counts: "don't send it" turns down a return,
    while as an opening message it would turn down the parcel. "Don't send it, cancel it" agrees to a return."""
    if proposal == "rto" and any(NAMES["rto"].search(c) and not re.search(_NO, c) for c in clauses(t)):
        return False
    return bool(_NEVER_SAID.search(t) or (proposal in _REJECTS and _REJECTS[proposal].search(t)))


# --------------------------------------------------------------- one of two offers
_FIRST = _any(r"^(?:the\s+)?(?:first|1st|former)\b|^option\s+(?:1|one)\b", r"^(?:pehla|pehle|pahla|pehli)\s+(?:wala|wali|waala|option)\b", r"^पहल[ाेी]\s+(?:वाला|वाले|वाली|विकल्प|तरीका|ऑप्शन)", r"^முதல்ல\s+சொன்ன|^முதல்(?:ாவது|\s+(?:ஆப்ஷன்|வழி|சொன்ன))")
_SECOND = _any(r"^(?:the\s+)?(?:second|2nd|latter|last\s+one)\b|^option\s+(?:2|two)\b|^jo\s+baad\s+(?:me|mein)\s+(?:bataya|bola|kaha)\b|^जो\s+बाद\s+में\s+(?:बताया|कहा|बोला)|^(?:கடைசியா|பின்னாடி)\s+சொன்ன", r"^(?:dusra|doosra|dusri|doosri|dusre)\s+(?:wala|wali|waala|option)\b", r"^दूसर[ाेी]\s+(?:वाला|वाले|वाली|विकल्प|तरीका|ऑप्शन)", r"^(?:இரண்டாவது|ரெண்டாவது)")
_LEAD_IN = re.compile(r"^(?:(?:ok|okay|yes|haan|ji|hmm|um|well|i'll\s+(?:go\s+with|take)|i\s+(?:want|prefer|choose)|go\s+with|let's\s+do|हाँ|हां|जी|ठीक\s+है|சரி|ஆமா|எனக்கு|mujhe|मुझे)\s+)+")
_DOUBT = _any(r"\b(?:not|no|nahi|mat|or|ya|day|time|floor|attempt|if|but)\b(?!\s*\d)|n't\b", r"नहीं|मत|(?<!\S)या(?=\s)|दिन|बार", r"இல்ல|வேண்டாம்|வேணாம்|மாடி|தடவை|முடியாது|நாள்")


def picks(t: str) -> int | None:
    parts = clauses(t)
    for c in parts[:2]:
        c = _LEAD_IN.sub("", c)
        if len(c.split()) <= 8 and "?" not in t and not _DOUBT.search(c):
            if _FIRST.search(c):
                return 1
            if _SECOND.search(c):
                return 2
    return None


