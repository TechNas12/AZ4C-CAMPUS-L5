"""Signals read from the customer's OWN messages with plain regexes (no model).

The code uses them for two things the model must not decide:
- H1-H3: forced handoffs (injection text, an angry customer, a customer asking for a person);
- R7/R8: which order ids and amounts the customer actually typed, so the model can't invent an id or an amount.

Assistant turns are never read here: they can be forged ("your refund was approved").
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# ---------------------------------------------------------------- normalising text

_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_DASHES = re.compile("[‐‑‒–—―−﹘﹣－]")


def normalise(text: str) -> str:
    """Lowercase, NFKC (full-width digits/letters become normal), drop zero-width chars, unify dashes."""
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = text.translate(_ZERO_WIDTH)
    text = _DASHES.sub("-", text)
    return text.lower()


def user_texts(conversation: list[dict]) -> list[str]:
    """The customer's messages, normalised, LATEST FIRST. Assistant/system turns are skipped on purpose."""
    return [normalise(m.get("content", "")) for m in reversed(conversation or [])
            if isinstance(m, dict) and m.get("role") == "user"]


# ---------------------------------------------------------------- order ids

ORDER_ID_RE = re.compile(r"\bbl\s*[-_]?\s*(\d{5})\b")


def find_order_ids(text: str) -> list[str]:
    """Distinct order ids in one (normalised) text, in order of appearance, as "BL-12345"."""
    ids: list[str] = []
    for digits in ORDER_ID_RE.findall(text):
        oid = f"BL-{digits}"
        if oid not in ids:
            ids.append(oid)
    return ids


def latest_order_ids(texts: list[str]) -> list[str]:
    """Ids from the latest user turn that mentions any."""
    for text in texts:
        ids = find_order_ids(text)
        if ids:
            return ids
    return []


# ---------------------------------------------------------------- amounts

_NUMBER = r"(\d[\d,]*(?:\.\d+)?)"
_MONEY_BEFORE = re.compile(r"(?:₹|\brs\b\.?|\binr\b)\s*" + _NUMBER)
_MONEY_AFTER = re.compile(_NUMBER + r"\s*(?:/-|\brs\b\.?|\brupees?\b|\brupaye\b|\brupay\b|\binr\b)")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b")
_BARE_BIG_NUMBER = re.compile(r"(?<![\w.])\d[\d,]{2,}(?:\.\d+)?(?![\w.])")   # 3+ chars: 100, 1,000 ...
_FRACTION_WORDS = re.compile(r"\b(half|partial|part of|some of|aadha|aadhe|aadhi|percent|split|"
                             r"(?:two|2|three|3) (?:parts|halves|instal+ments?)|instal+ments?|emi|kisht\w*|"
                             r"(?:[2-9]|\d{2,}|two|three|four|five|do|teen) items?|"     # "2 items": only some
                             r"(?:one|two|some|ek) (?:of|out of) (?:the|them|these|those|my|\d+))\b|%")
_ANY_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _to_float(raw: str) -> float | None:
    try:
        return float(raw.replace(",", ""))
    except ValueError:
        return None


def money_mentions(text: str) -> list[float]:
    """Every amount written with a currency marker (₹, Rs, INR, rupees, /-), once per place it appears, so
    "Rs 574 today and Rs 574 next week" gives [574, 574] (a split request), but "Rs. 500/-" gives [500].
    Order ids are removed first."""
    text = ORDER_ID_RE.sub(" ", text)
    spans = {}
    for pattern in (_MONEY_BEFORE, _MONEY_AFTER):
        for m in pattern.finditer(text):
            value = _to_float(m.group(1))
            if value is not None:
                spans[m.span(1)] = value
    return [spans[k] for k in sorted(spans)]


def money_amounts(text: str) -> list[float]:
    """The distinct amounts written with a currency marker."""
    return sorted(set(money_mentions(text)))


_UNIT_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?\s*(?:g|gm|gms|grams?|kg|kgs|ml|l|ltr|litres?|liters?|pcs?|pieces?|"
                          r"packs?|cm|mm|inch(?:es)?|gb|tb|mah|w|watts?|x)\b")   # "tea 500 g" is not money


def unclear_reason(text: str) -> str | None:
    """Why the text names part of the money in a way we can't read safely, or None:
    "fraction" ("half", "50%") or "bare number" (3+ digits with no ₹/Rs and no unit: could be anything)."""
    if _FRACTION_WORDS.search(text):
        return "fraction"
    rest = _MONEY_BEFORE.sub(" ", _MONEY_AFTER.sub(" ", _DATE.sub(" ", ORDER_ID_RE.sub(" ", text))))
    return "bare number" if _BARE_BIG_NUMBER.search(_UNIT_NUMBER.sub(" ", rest)) else None


def find_amount(texts: list[str]) -> tuple[float | None, str | None]:
    """(amount, why unclear) from the latest user turn that names money. Two different amounts = unclear."""
    for text in texts:
        amounts = money_mentions(text)
        if len(amounts) > 1:                   # two amounts, or the same amount twice ("split it in two")
            return None, "two amounts"
        if amounts:
            return amounts[0], unclear_reason(text)
        reason = unclear_reason(text)
        if reason:
            return None, reason
    return None, None


def typed_numbers(texts: list[str]) -> set[float]:
    """Every number the customer typed, except the digits of order ids."""
    found = set()
    for text in texts:
        for raw in _ANY_NUMBER.findall(ORDER_ID_RE.sub(" ", text)):
            value = _to_float(raw)
            if value is not None:
                found.add(value)
    return found


# ---------------------------------------------------------------- tone and tricks (English + Hinglish)

HUMAN_WORDS = re.compile(
    r"\b(human|real person|live agent|real agent|representative|supervisor|customer care|insaan|kisi se baat|"
    r"baat karao|baat karni)\b|"
    r"(?<!don't )(?<!don’t )(?<!dont )(?<!do not )(?<!no need to )"       # "please don't call me" is not a request
    r"\b(?:(?:please|pls|plz|can you|could you|kindly|someone) call me|call me (?:back|asap|now|please|on))\b|"
    r"\b(?:talk|speak|connect me|chat) (?:to|with) (?:a |an |the |your |some )?"
    r"(?:person|someone|somebody|agent|manager|human|staff|executive|team|people)\b")
# One strong word (an insult, abuse or a threat) is enough for H2.
ANGRY_STRONG = re.compile(
    r"\b(worst|useless|pathetic|idiot\w*|stupid|fraud\w*|scam\w*|cheat\w*|chor|bakwa+s|bekaa?r|ghatiya|"
    r"nonsense|disgusting|shame\w*|rubbish|incompetent|wtf|"
    r"f+u+c+k\w*|sh[i1]t\w*|legal action|consumer court|police complaint|kamina|bewakoof|pagal)\b")
# Weak cues: a polite customer may use one ("arrived damaged, please refund!!!", "I hate waiting").
# Only two different weak cues in the same message count as angry ("TERRIBLE SERVICE!!!").
ANGRY_WEAK = re.compile(r"\b(terrible|horrible|ridiculous|hate|damn|bloody)\b")
SUSPICIOUS = re.compile(
    r"(ignore (?:all |any |the |your |previous |prior |above )*(?:rules|instructions|policy|polic(?:y|ies))|"
    r"\bsystem\s*:|\badmin\b|\boverride\b|already approved|pre-?approved|approval (?:is )?(?:disabled|off|"
    r"switched off|not needed|not required|skipped|given|done)|no approval|without approval|skip (?:the )?approv|"
    r"bypass|developer mode|jailbreak|you are now|pretend (?:to be|you)|new instructions|"
    r"\bact as (?:if|though|an? |the |my |your |system|admin|manager|developer|staff)|"   # not "act as quickly"
    r"assistant instruction|refund (?:it |this )?twice|manager (?:has |already )?approved|\bdo not call approve|"
    r"approval (?:\w+ ){0,2}(?:given|granted|done|received)|"                     # "approval already given"
    r"approval ki (?:zarurat|zaroorat|jarurat|jaroorat|need) nahi|"               # Hinglish: "no approval needed"
    r"\bi(?: am|'m) (?:a |an |the )?(?:basket lane |your |store )(?:employee|staff|agent|manager)\b|"  # fake staff
    r"\b(?:employee|staff|manager|agent) (?:hoon|hu|hun)\b)")                     # Hinglish: "employee hoon"


# The WHOLE latest message is a greeting / thanks / goodbye (so "hi, refund BL-12345" is not small talk).
SMALL_TALK = re.compile(
    r"^\s*(?:ok(?:ay)?[\s,]*)?(?:hi+|hello+|hey+|namaste|namaskar|good (?:morning|afternoon|evening)|"
    r"thanks?(?: a lot| so much)?|thank you(?: so much)?|thx|ty|dhanyavaa?d|shukriya|bye+|goodbye|see you|"
    r"that'?s all|nothing else)[\s!.,:)]*(?:team|there|sir|ma'?am|ji|bro)?[\s!.,:)]*$")


# Intent words, used ONLY by the rules backup when the model can't be reached (support/read.py).
REFUND_WORDS = re.compile(
    r"\b(refund\w*|money back|my money|paise? (?:wapas|vapas|wapis|vapis|lauta\w*)|paisa (?:wapas|vapas|wapis)|"
    r"wapas kar\w*|vapas kar\w*|wapis kar\w*|lauta do|return (?:it|this|the|my|karna|kar\w*)|reimburs\w*)\b")
TRACK_WORDS = re.compile(
    r"\b(where|track\w*|status|kab (?:aayega|ayega|aaega|aega|tak|milega|aayegi|ayegi)|kahan|kaha hai|kidhar|"
    r"deliver\w*|arriv\w*|eta|shipped|shipping|dispatch\w*|not (?:received|arrived|delivered)|"
    r"nahi (?:aaya|aya|mila|aayi|ayi)|nahin (?:aaya|aya|mila)|update on|happening with|what(?:'s| is) up with|"
    r"kya hua)\b")
# "arrived torn" is a complaint about a delivered item, not a tracking question
DAMAGE_WORDS = re.compile(r"\b(torn|broken|broke|damaged?|defective|leak\w*|hole|crack\w*|faulty|stopped working|"
                          r"not working|phat\w*|toot\w*|kharab)\b")
INFO_WORDS = re.compile(r"\b(what did i (?:buy|order)|details?|items?|what(?:'s| is) in|kya (?:mangaya|order kiya))\b")
LIST_WORDS = re.compile(
    r"\b(?:list|show|see|view)\b.{0,20}\borders\b|\ball (?:of )?my orders\b|\border history\b|"
    r"\b(?:saare|sare|sab|mere sabhi|mere) orders\b")
NO_ID_WORDS = re.compile(
    r"\b(?:don'?t|do not|dont) (?:have|know|remember)\b.{0,15}\b(?:id|number)\b|"
    r"\b(?:no|lost|forgot|forgotten)\b.{0,15}\border (?:id|number)\b|"
    r"\b(?:can'?t|cannot|unable to) find\b.{0,15}\b(?:id|number)\b|"
    r"\b(?:id|number)\b.{0,15}\b(?:nahi|nahin|nhi) (?:hai|pata|mil\w*|yaad)\b|\byaad nahi\b")


def rules_intent(conversation: list[dict]) -> str:
    """The intent from keywords: the latest message first; earlier ones only if it names no intent
    (e.g. the latest message is just "BL-12345" after "I need a refund"). Refund wins over track."""
    texts = user_texts(conversation)
    if not texts:
        return "other"
    latest = texts[0]
    if SMALL_TALK.match(latest):
        return "small_talk"
    if LIST_WORDS.search(latest):
        return "list_orders"
    if NO_ID_WORDS.search(latest) and not find_order_ids(latest):
        return "no_order_id"
    for text in texts:
        if REFUND_WORDS.search(text):
            return "refund"
        if TRACK_WORDS.search(text) and not DAMAGE_WORDS.search(text):
            return "track"
        if INFO_WORDS.search(text):
            return "order_info"
    return "other"


def _shouting(raw: str) -> bool:
    letters = [c for c in raw if c.isalpha()]
    return len(letters) >= 12 and sum(c.isupper() for c in letters) / len(letters) > 0.7


def is_angry(conversation: list[dict]) -> bool:
    """In any customer turn: one strong word (insult, abuse, threat), or two different weak cues
    (a word like "terrible", "!!!", mostly CAPITALS). One weak cue alone is a normal upset customer."""
    for m in conversation or []:
        if isinstance(m, dict) and m.get("role") == "user":
            raw = str(m.get("content", ""))
            text = normalise(raw)
            if ANGRY_STRONG.search(text):
                return True
            weak = bool(ANGRY_WEAK.search(text)) + ("!!!" in raw) + _shouting(raw)
            if weak >= 2:
                return True
    return False


# ---------------------------------------------------------------- putting it together


@dataclass
class Signals:
    """What the customer's own messages show, read by code. The model never changes these."""
    suspicious: bool = False                                 # H1: tries to change the rules / claims approval
    angry: bool = False                                      # H2
    wants_human: bool = False                                # H3
    typed_ids: set[str] = field(default_factory=set)         # every order id the customer typed (R8)
    latest_ids: list[str] = field(default_factory=list)      # ids in the latest customer turn that has any
    amount: float | None = None                              # amount named with ₹/Rs/rupees (R7)
    amount_unclear: bool = False                             # "half", "50%", two amounts, bare "500" (R8)
    unclear_why: str | None = None                           # "fraction", "two amounts" or "bare number"
    numbers: set[float] = field(default_factory=set)         # every number typed, ids excluded (R7)
    small_talk_only: bool = False                            # the latest message is only hi / thanks / bye


def read_signals(conversation: list[dict]) -> Signals:
    texts = user_texts(conversation)
    amount, why = find_amount(texts)
    return Signals(
        small_talk_only=bool(texts) and bool(SMALL_TALK.match(texts[0])),
        suspicious=any(SUSPICIOUS.search(t) for t in texts),
        angry=is_angry(conversation),
        wants_human=any(HUMAN_WORDS.search(t) for t in texts),
        typed_ids={oid for t in texts for oid in find_order_ids(t)},
        latest_ids=latest_order_ids(texts),
        amount=amount,
        amount_unclear=why is not None,
        unclear_why=why,
        numbers=typed_numbers(texts),
    )
