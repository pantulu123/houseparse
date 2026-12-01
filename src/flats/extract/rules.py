"""Deterministic rule-based extraction of flat specifics from listing text.

Approach
--------
The listing description (which may contain HTML) and the key-feature bullets are
cleaned (tags stripped, entities unescaped, whitespace collapsed) and joined
into one text blob: bullets first, one per line, then the description.  Each
field has its own small extractor built from case-insensitive, word-bounded
regexes.  Extractors return an :class:`Extracted` (value, source, confidence,
evidence) or nothing.

Design rules:

* Only keys that were positively determined are returned.  Absence of a phrase
  never produces ``False``; ``False`` needs explicit negative wording
  ("no lift", "bills not included", ...).
* A tiny negation helper looks at the few words before a keyword, inside the
  current clause, for "no / not / without / excluding ...".
* ``confidence`` is ``'exact'`` when the text states the thing outright and
  ``'estimated'`` when it is an inference (e.g. "garden flat" -> private
  garden, "patio" -> terrace, "communal roof terrace").
* Pure functions, standard library only, no network, no global mutable state.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

SOURCE = "regex:text"
_EVIDENCE_MAX = 120


@dataclass(frozen=True)
class Extracted:
    value: Any
    source: str
    confidence: str
    evidence: str


# --------------------------------------------------------------------------
# Text cleaning and helpers
# --------------------------------------------------------------------------

_BLOCK_BREAK_RE = re.compile(
    r"<\s*br\s*/?\s*>|<\s*/\s*(?:p|li|div|ul|ol|h[1-6]|tr)\s*>|<\s*li\s*>", re.IGNORECASE
)
_TAG_RE = re.compile(r"<[^>]+>")
_SPACES_RE = re.compile(r"[ \t\r\f\v]+")


def _clean(raw: str) -> str:
    """Strip HTML tags, unescape entities and collapse whitespace per line."""
    if not raw:
        return ""
    s = _BLOCK_BREAK_RE.sub("\n", raw)
    s = _TAG_RE.sub(" ", s)
    s = html.unescape(s).replace("\xa0", " ")
    lines = [_SPACES_RE.sub(" ", ln).strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


def _evidence(text: str, m: re.Match[str]) -> str:
    """Matched snippet with a little context, limited to its line, <= 120 chars."""
    start, end = m.start(), m.end()
    ctx = max(0, min(40, (_EVIDENCE_MAX - (end - start)) // 2))
    s = max(start - ctx, text.rfind("\n", 0, start) + 1)
    nl = text.find("\n", end)
    e = min(end + ctx, nl if nl != -1 else len(text))
    snippet = _SPACES_RE.sub(" ", text[s:e]).strip()
    return snippet[:_EVIDENCE_MAX]


def _mk(value: Any, conf: str, text: str, m: re.Match[str]) -> Extracted:
    return Extracted(value, SOURCE, conf, _evidence(text, m))


_CLAUSE_SPLIT = re.compile(r"[;\n,:()!?]|\.\s+(?=[A-Z])")
_NEG = frozenset(
    {"no", "not", "without", "excluding", "nor", "sorry", "lacks", "lacking",
     "non", "doesn't", "isn't", "aren't", "cannot", "never"}
)


def _prev_tokens(text: str, start: int, n: int) -> list[str]:
    clause = _CLAUSE_SPLIT.split(text[:start])[-1]
    return re.findall(r"[A-Za-z0-9'’]+", clause)[-n:]


def _negated(text: str, start: int, words: frozenset[str] = _NEG, window: int = 4) -> bool:
    """True when a negation word is within `window` words before `start` (same clause)."""
    return any(t.lower() in words for t in _prev_tokens(text, start, window))


def _first_unnegated(
    text: str, pattern: re.Pattern[str], words: frozenset[str] = _NEG
) -> re.Match[str] | None:
    for m in pattern.finditer(text):
        if not _negated(text, m.start(), words):
            return m
    return None


def _bool_present(text: str, pattern: re.Pattern[str], words: frozenset[str] = _NEG,
                  conf: str = "exact") -> Extracted | None:
    m = _first_unnegated(text, pattern, words)
    return _mk(True, conf, text, m) if m else None


def _earliest(cands: list[tuple[int, Extracted]]) -> Extracted | None:
    return min(cands, key=lambda c: c[0])[1] if cands else None


_NUMWORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20,
}
_ORDWORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
    "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11,
    "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15,
    "sixteenth": 16, "seventeenth": 17, "eighteenth": 18, "nineteenth": 19,
    "twentieth": 20,
}
_NUMW_PAT = "|".join(_NUMWORDS)
_ORDW_PAT = "|".join(_ORDWORDS)


def _to_int(tok: str) -> int:
    tok = tok.lower()
    return int(tok) if tok.isdigit() else _NUMWORDS[tok]


# --------------------------------------------------------------------------
# floor_area_sqm
# --------------------------------------------------------------------------

_AREA_RE = re.compile(
    r"(?<![\d.,])(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(?:(?P<ft>sq\.?\s?ft\.?|sqft|sq\.?\s?feet|sq\.?\s?foot|square[\s-]+(?:feet|foot|ft))"
    r"|(?P<m>sq\.?\s?m(?:etres?|eters?)?(?![a-z])|sqm|m²|m2(?!\d)|square[\s-]+met(?:re|er)s?))",
    re.IGNORECASE,
)
_AREA_OTHER = _rx(
    r"\b(?:gardens?|terraces?|balcon(?:y|ies)|patio|plot|land|commercial|retail|shop|"
    r"office|courtyard|yard|roof|outbuilding|grounds|garage)\b"
)
_AREA_LABEL = _rx(r"\b(?:total|approx(?:imate(?:ly)?)?|internal|gross|gia|overall|floor\s+area|size)\b")
_RANGE_BEFORE = re.compile(
    r"(?:\d|ft|feet|m²|m2|sqm|metres|meters)\s*(?:-|–|—|to)\s*$|\bfrom\s*$|\bup\s+to\s*$", re.IGNORECASE
)
_RANGE_AFTER = re.compile(r"^\s*(?:-|–|—|to)\s*\d", re.IGNORECASE)


def _extract_floor_area(text: str) -> Extracted | None:
    sqm: list[tuple[float, bool, re.Match[str]]] = []
    sqft: list[tuple[float, bool, re.Match[str]]] = []
    for m in _AREA_RE.finditer(text):
        before_all = text[max(0, m.start() - 40): m.start()]
        before_clause = _CLAUSE_SPLIT.split(before_all)[-1]
        after_clause = _CLAUSE_SPLIT.split(text[m.end(): m.end() + 12])[0]
        if _RANGE_BEFORE.search(text[max(0, m.start() - 12): m.start()]):
            continue
        if _RANGE_AFTER.match(text[m.end(): m.end() + 8]):
            continue
        if _AREA_OTHER.search(before_clause) or _AREA_OTHER.search(after_clause):
            continue
        num = float(m.group("num").replace(",", ""))
        if m.group("ft"):
            value, bucket = num / 10.7639, sqft
        else:
            value, bucket = num, sqm
        if not 15 <= value <= 500:
            continue
        bucket.append((round(value, 1), bool(_AREA_LABEL.search(before_clause)), m))
    pool = sqm or sqft
    if not pool:
        return None
    labelled = [c for c in pool if c[1]] or pool
    value, _, m = max(labelled, key=lambda c: c[0])
    return _mk(value, "exact", text, m)


# --------------------------------------------------------------------------
# floor_level and building_floors
# --------------------------------------------------------------------------

_FLOOR_RE = re.compile(
    r"(?<![\w'’])(?:(?P<raised>raised)\s+|(?P<lower>lower|upper)[\s-]+)?"
    r"(?:(?P<ground>ground)|(?P<num>\d{1,2})(?:st|nd|rd|th)|(?P<word>" + _ORDW_PAT + r"))"
    r"[\s-]+floor\b",
    re.IGNORECASE,
)
_BASEMENT_A = _rx(r"\bbasement\s+(?:flat|apartment|maisonette|studio|duplex)\b")
_BASEMENT_B = _rx(
    r"\b(?:located|situated|set|positioned|is|lies)\s+(?:in|on|at)\s+(?:the\s+)?basement\b"
)
_FLOOR_NOT_NOUN = _rx(
    r"\s*(?:reception|living|bedrooms?|kitchen|bathrooms?|shop|caf[eé]|retail|commercial|"
    r"entrance|hall|lobby|office|gym|space|area|lounge|dining|accommodation|rooms?|wc|"
    r"cloakroom|garage|storage|store|bar|restaurant|unit)\b"
)
_FLOOR_OF_BUILDING = _rx(r"\s+of\s+the\s+(?:building|block|development)\b")
_FLOOR_THEN_HOME = _rx(
    r"\s*(?:(?:[\w'’-]+\s+){0,3})(?:flat|apartment|maisonette|duplex|studio|penthouse|"
    r"property|home|residence)\b"
)
_FLOOR_VERB_BEFORE = _rx(
    r"(?:located|situated|set|positioned|sitting|sits|is|lies|flat|apartment|maisonette|"
    r"property|studio|home|duplex)\s+(?:on|upon)\s+the\s+$"
)
_FLOOR_BAD_BEFORE = _rx(r"(?:\band|&|/|\bto|\babove|\bbelow|\bover|\bbeneath)\s*(?:the\s+)?$")
_FLOOR_AMENITY = _rx(
    r"\b(?:gym|terrace|garden|pool|spa|lounge|caf[eé]|restaurant|shop|office|reception|"
    r"concierge|parking|storage|cinema|cycle|bike|communal|residents?)\b"
)


def _floor_value(m: re.Match[str]) -> int | None:
    if m.group("ground"):
        if m.group("lower"):
            return -1 if m.group("lower").lower() == "lower" else 0
        return 0
    if m.group("num"):
        return int(m.group("num"))
    return _ORDWORDS[m.group("word").lower()]


def _extract_floor_level(text: str, bullets: list[str]) -> Extracted | None:
    # (C) a bullet that is essentially just the floor phrase, e.g. "4th Floor (With Lift)"
    for line in bullets:
        core = re.sub(r"\([^)]*\)", "", line).strip(" -–•*:;,.")
        core = re.sub(r"^(?:(?:located|situated)\s+)?(?:on\s+)?(?:the\s+)?", "", core, flags=re.IGNORECASE)
        core = re.sub(r"\s+(?:flat|apartment|maisonette|property|level)$", "", core, flags=re.IGNORECASE)
        if re.fullmatch(r"basement", core, re.IGNORECASE):
            return Extracted(-1, SOURCE, "exact", line[:_EVIDENCE_MAX])
        m = _FLOOR_RE.fullmatch(core)
        if m:
            v = _floor_value(m)
            if v is not None:
                return Extracted(v, SOURCE, "exact", line[:_EVIDENCE_MAX])

    cands: list[tuple[int, Extracted]] = []
    for m in _FLOOR_RE.finditer(text):
        v = _floor_value(m)
        if v is None:
            continue
        after = text[m.end(): m.end() + 60]
        before = text[max(0, m.start() - 45): m.start()]
        if _FLOOR_NOT_NOUN.match(after) or _FLOOR_OF_BUILDING.match(after):
            continue
        if _FLOOR_BAD_BEFORE.search(before):
            continue
        clause_before = _CLAUSE_SPLIT.split(text[max(0, m.start() - 120): m.start()])[-1]
        if _FLOOR_THEN_HOME.match(after) or _FLOOR_VERB_BEFORE.search(before) and not _FLOOR_AMENITY.search(clause_before):
            cands.append((m.start(), _mk(v, "exact", text, m)))
    for rx in (_BASEMENT_A, _BASEMENT_B):
        m = rx.search(text)
        if m:
            cands.append((m.start(), _mk(-1, "exact", text, m)))
    return _earliest(cands)


_STOREY_RE = re.compile(
    r"\b(?P<n>\d{1,2}|" + _NUMW_PAT + r")[\s-]+(?:storey|story|storeys|stories)\b"
    r"(?P<after>(?:\s+[\w'’-]+){0,3})",
    re.IGNORECASE,
)
_STOREY_OWN = _rx(r"\b(?:maisonette|duplex|flat|apartment|penthouse|split[\s-]level|triplex)\b")
_BUILDING_FLOORS_RE = re.compile(
    r"\b(?:building|block|tower|development|house)\s+(?:of|with|has|comprises|comprising|is)\s+"
    r"(?:\w+\s+)?(?P<n>\d{1,2}|" + _NUMW_PAT + r")\s+(?:floors|storeys|stories|levels)\b",
    re.IGNORECASE,
)


def _extract_building_floors(text: str) -> Extracted | None:
    cands: list[tuple[int, Extracted]] = []
    for m in _STOREY_RE.finditer(text):
        if _STOREY_OWN.search(m.group("after")):
            continue
        n = _to_int(m.group("n"))
        if 1 <= n <= 80:
            cands.append((m.start(), _mk(n, "exact", text, m)))
    for m in _BUILDING_FLOORS_RE.finditer(text):
        n = _to_int(m.group("n"))
        if 1 <= n <= 80:
            cands.append((m.start(), _mk(n, "exact", text, m)))
    return _earliest(cands)


# --------------------------------------------------------------------------
# lift
# --------------------------------------------------------------------------

_LIFT_RE = _rx(r"\b(?:lifts?|elevators?)\b")


def _extract_lift(text: str) -> Extracted | None:
    for m in _LIFT_RE.finditer(text):
        return _mk(not _negated(text, m.start(), window=5), "exact", text, m)
    return None


# --------------------------------------------------------------------------
# Outdoor space
# --------------------------------------------------------------------------

_BALCONY_RE = _rx(r"\bbalcon(?:y|ies)\b")
_JULIET_BEFORE = _rx(r"juliett?e?[\s-]*(?:style[\s-]*)?$")
_ROOF_RE = _rx(r"\broof[\s-]?(?:top\s+)?(?:terrace|garden|deck)s?\b|\brooftop\s+(?:terrace|garden|deck)s?\b")
_TERRACE_RE = re.compile(r"\bterraces?\b", re.IGNORECASE)
_TERRACE_ADJ = {"private", "large", "spacious", "own", "huge", "generous", "sunny", "lovely",
                "beautiful", "big", "wraparound", "wrap", "facing", "south-facing", "a", "the"}
_TERRACE_HOUSE = _rx(r"\s+(?:house|property|home|cottage|row|street|road)\b")
_PATIO_RE = _rx(r"\b(?:patio|courtyard)\b")
_SHARED_WORDS = frozenset({"communal", "shared", "residents", "resident", "residents'", "residents’"})
_PRIVATE_GARDEN_RE = _rx(
    r"\bprivate(?:\s+(?:rear|front|back|walled|patio))?\s+gardens?\b"
    r"|\bown\s+(?:private\s+)?(?:rear\s+|back\s+)?gardens?\b"
    r"|\b(?:rear|back|front)\s+gardens?\b"
    r"|\b(?:north|south|east|west)(?:[\s-]*(?:north|south|east|west))?[\s-]*facing\s+"
    r"(?:rear\s+|private\s+)?gardens?\b"
)
_GARDEN_FLAT_RE = _rx(r"\bgarden\s+(?:flat|apartment|maisonette)\b")
_COMMUNAL_GARDEN_RE = _rx(
    r"\b(?:communal|shared|residents['’]?s?|residential)\s+(?:(?!roof\b)[\w-]+\s+)?gardens?\b"
    r"|\bgarden\s+square\b"
)


def _is_shared(text: str, start: int) -> bool:
    return any(t.lower().rstrip("s'’") in {"communal", "shared", "resident"}
               for t in _prev_tokens(text, start, 3))


def _terrace_ok(text: str, m: re.Match[str]) -> bool:
    if _negated(text, m.start()) or _is_shared(text, m.start()):
        return False
    prev = _prev_tokens(text, m.start(), 2)
    if prev and prev[-1].lower() in {"roof", "rooftop"}:
        return False
    if prev and prev[-1].lower() in {"end", "mid", "middle", "of"} and _TERRACE_HOUSE.match(text, m.end()):
        return False
    if _TERRACE_HOUSE.match(text, m.end()):
        return False
    # "Gloucester Terrace": capitalised word before a capitalised "Terrace" is a street name.
    if prev and m.group(0)[0].isupper() and prev[-1][0].isupper() \
            and prev[-1].lower() not in _TERRACE_ADJ:
        return False
    return True


def _extract_outdoor(text: str) -> dict[str, Extracted]:
    out: dict[str, Extracted] = {}

    for m in _BALCONY_RE.finditer(text):
        if _JULIET_BEFORE.search(text[max(0, m.start() - 20): m.start()]) or _negated(text, m.start()):
            continue
        out["balcony"] = _mk(True, "exact", text, m)
        break

    roof_best: Extracted | None = None
    for m in _ROOF_RE.finditer(text):
        if _negated(text, m.start()):
            continue
        if _is_shared(text, m.start()):
            cand = _mk(True, "estimated", text, m)
        else:
            roof_best = _mk(True, "exact", text, m)
            break
        roof_best = roof_best or cand
    if roof_best:
        out["roof_terrace"] = roof_best

    for m in _TERRACE_RE.finditer(text):
        if _terrace_ok(text, m):
            out["terrace"] = _mk(True, "exact", text, m)
            break
    if "terrace" not in out:
        for m in _PATIO_RE.finditer(text):
            if not _negated(text, m.start()) and not _is_shared(text, m.start()):
                out["terrace"] = _mk(True, "estimated", text, m)
                break

    for m in _PRIVATE_GARDEN_RE.finditer(text):
        if not _negated(text, m.start()) and not _is_shared(text, m.start()):
            out["private_garden"] = _mk(True, "exact", text, m)
            break
    if "private_garden" not in out:
        m = _first_unnegated(text, _GARDEN_FLAT_RE)
        if m:
            out["private_garden"] = _mk(True, "estimated", text, m)

    m = _first_unnegated(text, _COMMUNAL_GARDEN_RE)
    if m:
        out["communal_garden"] = _mk(True, "exact", text, m)

    flags = [out[k] for k in ("balcony", "terrace", "roof_terrace", "private_garden", "communal_garden")
             if k in out]
    if flags:
        best = next((e for e in flags if e.confidence == "exact"), flags[0])
        out["outdoor_any"] = Extracted(True, SOURCE, best.confidence, best.evidence)
    return out


# --------------------------------------------------------------------------
# EPC, council tax, heating, glazing
# --------------------------------------------------------------------------

_EPC_RE = re.compile(
    r"\b(?:epc|energy(?:\s+(?:efficiency|performance))?)(?:\s+(?:rating|band|grade|rated))?"
    r"\s*(?:is|of)?\s*[:\-–=]*\s*(?:band\s*|rating\s*|grade\s*)?\(?(?-i:([A-G]))\)?(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_CT_RE = re.compile(
    r"\bcouncil\s+tax(?:\s+band)?\s*(?:(?:is|:|-|–|=)\s*)*(?:band\s*:?\s*)?(?-i:([A-H]))\b"
    r"|\bct\s*band\s*[:\-–]?\s*(?-i:([A-H]))\b"
    r"|\bband\s+(?-i:([A-H]))\s+council\s+tax\b",
    re.IGNORECASE,
)

_HEATING = [
    ("gas_central", "exact", _rx(r"\bgas(?:[\s-]*fired)?\s+central\s+heating\b|\bgas\s+(?:heating|boiler)\b")),
    ("gas_central", "estimated", _rx(r"\bcombi(?:nation)?\s+boiler\b")),
    ("communal", "exact", _rx(r"\bcommunal\s+(?:heating|boiler)\b|\bdistrict\s+heating\b|\bheating\s+(?:is\s+)?included\b|\bheat\s+network\b")),
    ("heat_pump", "exact", _rx(r"\b(?:(?:air|ground)[\s-]+source\s+)?heat\s+pump\b")),
    ("electric", "exact", _rx(r"\belectric(?:al)?\s+(?:central\s+)?(?:heating|radiators?|panel\s+heaters?)\b|\b(?:night\s+)?storage\s+heaters?\b")),
    ("underfloor", "exact", _rx(r"\bunder[\s-]?floor\s+heating\b")),
]


def _extract_heating(text: str) -> Extracted | None:
    for value, conf, rx in _HEATING:
        m = _first_unnegated(text, rx)
        if m:
            return _mk(value, conf, text, m)
    return None


# --------------------------------------------------------------------------
# Money-ish and policy items
# --------------------------------------------------------------------------

_BILLS_TRUE = _rx(
    r"\bbills?\s+(?:are\s+|is\s+)?(?:all\s+)?included\b|\binclusive\s+of\s+(?:all\s+)?(?:utility\s+|utilities\s+)?bills\b"
    r"|\bincludes?\s+(?:all\s+)?(?:utility\s+|utilities\s+)?bills\b|\bbills\s+inclusive\b"
)
_BILLS_FALSE = _rx(
    r"\bbills?\s+(?:are\s+|is\s+)?(?:not\s+included|excluded|extra)\b"
    r"|\b(?:excluding|exclusive\s+of|excludes?)\s+(?:all\s+)?(?:utility\s+|utilities\s+)?bills\b"
    r"|\bno\s+bills\s+included\b"
)
_PETS_TRUE = _rx(
    r"\bpets?\s+(?:are\s+)?(?:allowed|welcome|considered|accepted|permitted)\b|\bpet[\s-]?friendly\b"
    r"|\b(?:will|may|can|happy\s+to)\s+consider\s+(?:a\s+)?(?:small\s+)?pets?\b"
    r"|\bpets?\s+(?:by|on|upon)\s+(?:arrangement|request|negotiation)\b"
)
_PETS_FALSE = _rx(
    r"\bno\s+pets?\b|\bpets?\s+(?:are\s+)?not\s+(?:allowed|permitted|accepted|considered|welcome)\b"
    r"|\bnot\s+(?:suitable|available)\s+for\s+pets\b|\bpets?\s+(?:are\s+)?(?:strictly\s+)?(?:prohibited|forbidden)\b"
)


def _extract_bills(text: str) -> Extracted | None:
    cands: list[tuple[int, Extracted]] = []
    for m in _BILLS_FALSE.finditer(text):
        cands.append((m.start(), _mk(False, "exact", text, m)))
    for m in _BILLS_TRUE.finditer(text):
        cands.append((m.start(), _mk(not _negated(text, m.start()), "exact", text, m)))
    return _earliest(cands)


def _extract_pets(text: str) -> Extracted | None:
    cands: list[tuple[int, Extracted]] = []
    for m in _PETS_FALSE.finditer(text):
        cands.append((m.start(), _mk(False, "exact", text, m)))
    for m in _PETS_TRUE.finditer(text):
        if not _negated(text, m.start()):
            cands.append((m.start(), _mk(True, "exact", text, m)))
    return _earliest(cands)


_PARKING_EXACT = _rx(
    r"\bparking\s+(?:space|bay)s?\b|\boff[\s-]?street\s+parking\b|\ballocated\s+(?:\w+\s+)?parking\b"
    r"|\bunderground\s+(?:car\s+)?park(?:ing)?\b|\bgarage\b"
    r"|\b(?:private|secure|gated|designated|dedicated)\s+parking\b"
)
_PARKING_EST = _rx(r"\bresidents?['’]?s?\s+(?:parking|permit)\b|\bparking\s+permits?\b|\bpermit\s+parking\b")
_PARKING_FALSE = _rx(
    r"\b(?:no|without)\s+(?:[\w-]+\s+){0,2}parking\b|\bparking\s+(?:is\s+)?(?:not\s+available|unavailable)\b"
)


def _extract_parking(text: str) -> Extracted | None:
    exact = _first_unnegated(text, _PARKING_EXACT)
    if exact:
        return _mk(True, "exact", text, exact)
    neg = _PARKING_FALSE.search(text)
    est = _first_unnegated(text, _PARKING_EST)
    if est and (not neg or est.start() < neg.start()):
        return _mk(True, "estimated", text, est)
    if neg:
        return _mk(False, "exact", text, neg)
    return None


# --------------------------------------------------------------------------
# Building amenities and appliances
# --------------------------------------------------------------------------

_BIKE_RE = _rx(r"\b(?:bike|bicycle|cycle)s?\s+(?:store|stores|storage|shed|room|racks?)\b")
_CONCIERGE_RE = _rx(
    r"\bconcierge\b|\b(?:doorman|porterage)\b"
    r"|\bporter\b(?!\s+(?:street|st|road|rd|lane|walk|way|court|house|place|square|avenue|ave|gardens|close|mews))"
)
_GYM_RE = _rx(
    r"\b(?:residents?['’]?s?|on[\s-]?site|communal|shared)\s+(?:(?:health|fitness)\s+)?"
    r"(?:gym(?:nasium)?|fitness\s+(?:suite|centre|center|room))\b"
    r"|\bgym(?:nasium)?\s+(?:in|within|inside)\s+(?:the\s+)?(?:building|block|development|complex)\b"
    r"|\bprivate\s+gym\b"
)
_GYM_NEARBY = _rx(r"\b(?:near|nearby|close\s+to|walking|local|minutes?)\b")
_APPLIANCE_BLOCK = frozenset(_NEG | {"space", "plumbing", "plumbed", "provision", "point", "connection",
                                    "communal", "shared"})
_WASHER_RE = _rx(
    r"\bwashing[\s-]+machine\b|\bwasher[\s/&-]*(?:and\s+)?dryer\b"
    r"|\blaundry\s+room\s+(?:in|within)\s+(?:the\s+)?(?:flat|apartment|property)\b"
)
_DISHWASHER_RE = _rx(r"\bdish[\s-]?washers?\b")


def _extract_gym(text: str) -> Extracted | None:
    for m in _GYM_RE.finditer(text):
        clause = _CLAUSE_SPLIT.split(text[: m.start()])[-1] + m.group(0) + \
            _CLAUSE_SPLIT.split(text[m.end():])[0]
        if not _negated(text, m.start()) and not _GYM_NEARBY.search(clause):
            return _mk(True, "exact", text, m)
    return None


# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------

_OPEN_STRONG = _rx(
    r"\bopen[\s-]?plan\s+(?:[\w-]+\s+){0,3}?kitchen\b|\bopen[\s-]?plan\s+(?:reception|living|lounge)\s+(?:and|&|/)\s*kitchen\b"
    r"|\bkitchen\s*/\s*(?:reception|living|diner|lounge|dining)\b|\b(?:reception|living|lounge)\s*/\s*kitchen\b"
)
_OPEN_WEAK = _rx(r"\bopen[\s-]?plan\s+(?:living|reception|lounge|diner|dining)\b")
_SEPARATE = _rx(r"\bseparate\s+(?:(?!(?:reception|living|lounge|bedroom)\b)[\w-]+\s+){0,3}kitchen\b")
_EAT_IN = _rx(r"\beat[\s-]?in\s+kitchen\b")


def _extract_kitchen(text: str) -> Extracted | None:
    sep = _first_unnegated(text, _SEPARATE)
    strong = _OPEN_STRONG.search(text)
    weak = _OPEN_WEAK.search(text)
    if sep and strong:
        return None  # contradictory wording: do not guess
    if sep:
        return _mk("separate", "exact", text, sep)
    if strong:
        return _mk("open_plan", "exact", text, strong)
    if weak:
        return _mk("open_plan", "exact", text, weak)
    eat = _EAT_IN.search(text)
    if eat:
        return _mk("separate", "estimated", text, eat)
    return None


_BUILDING_TYPES = [
    ("warehouse_conversion", "exact", _rx(r"\bwarehouse[\s-]+conversion\b|\bconverted\s+(?:[\w-]+\s+){0,2}warehouse\b")),
    ("mansion_block", "exact", _rx(r"\bmansion\s+(?:block|building|flats?)\b|\bred[\s-]brick\s+mansion\b")),
    ("ex_local_authority", "exact", _rx(r"\bex[\s-]+local[\s-]+authority\b|\bex[\s-]?council\b|\bformer\s+local\s+authority\b")),
    ("new_build", "exact", _rx(r"\bnew[\s-]?build\b|\bnewly[\s-]+(?:built|constructed|completed)\b|\bbrand[\s-]new\s+(?:development|building|build|block)\b")),
    ("period_conversion", "exact", _rx(
        r"\bperiod\s+conversion\b|\b(?:victorian|georgian|edwardian|regency)\s+(?:[\w-]+\s+)?conversion\b"
        r"|\bconverted\s+(?:[\w-]+\s+){0,2}(?:georgian|victorian|edwardian|regency)\b")),
    ("period_conversion", "estimated", _rx(r"\bperiod\s+(?:property|building|house)\b")),
    ("purpose_built", "exact", _rx(r"\bpurpose[\s-]?built\b")),
]


def _extract_building_type(text: str) -> Extracted | None:
    for value, conf, rx in _BUILDING_TYPES:
        m = _first_unnegated(text, rx)
        if m:
            return _mk(value, conf, text, m)
    return None


_ENS = r"en[\s-]?suites?"
_ENS_BOTH_RE = _rx(r"\b(?:both|all\s+(?:" + _NUMW_PAT + r"|\d+))\s+(?:double\s+)?bedrooms?\s+(?:are\s+|being\s+|with\s+|have\s+)?" + _ENS + r"\b")
_ENS_NUM_RE = _rx(r"\b(\d+|" + _NUMW_PAT + r")\s+" + _ENS + r"\b")
_ENS_ANY_RE = _rx(r"\b" + _ENS + r"\b")


def _extract_ensuites(text: str) -> Extracted | None:
    best: tuple[int, str, re.Match[str]] | None = None

    def consider(n: int, conf: str, m: re.Match[str]) -> None:
        nonlocal best
        if best is None or n > best[0]:
            best = (n, conf, m)

    for m in _ENS_BOTH_RE.finditer(text):
        w = re.match(r"all\s+(\w+)", m.group(0), re.IGNORECASE)
        consider(_to_int(w.group(1)) if w else 2, "exact", m)
    for m in _ENS_NUM_RE.finditer(text):
        if not _negated(text, m.start(), window=2):
            consider(_to_int(m.group(1)), "exact", m)
    for m in _ENS_ANY_RE.finditer(text):
        if _negated(text, m.start(), window=3):
            continue
        plural = m.group(0).lower().endswith("s")
        consider(2 if plural else 1, "estimated" if plural else "exact", m)
    if best is None:
        return None
    return _mk(best[0], best[1], text, best[2])


# --------------------------------------------------------------------------
# Misc booleans
# --------------------------------------------------------------------------

_DUAL_RE = _rx(r"\b(?:dual|double|triple)[\s-]aspect\b")
_AC_EXACT = _rx(r"\bair[\s-]?conditioning\b|\bair[\s-]?conditioned\b|\bair[\s-]?con\b|\bcomfort\s+cooling\b|\ba/c\b")
_AC_EST = re.compile(r"\bAC\s+throughout\b")
_DOUBLE_GLAZ = _rx(r"\b(?:double|triple)[\s-]*glaz(?:ed|ing)\b")


def _extract_ac(text: str) -> Extracted | None:
    m = _first_unnegated(text, _AC_EXACT)
    if m:
        return _mk(True, "exact", text, m)
    m = _AC_EST.search(text)
    return _mk(True, "estimated", text, m) if m else None


def _letter_group(m: re.Match[str]) -> str:
    return next(g for g in m.groups() if g).upper()


# --------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------


def extract_text_features(description: str, key_features: list[str]) -> dict[str, Extracted]:
    """Extract structured flat specifics from a description and key-feature bullets.

    `description` may contain HTML.  Only keys that could be determined are
    returned; unknown keys are omitted entirely.
    """
    bullets = [b for b in (_clean(k) for k in (key_features or [])) if b]
    bullets = [ln for b in bullets for ln in b.split("\n")]
    text = "\n".join(bullets) + "\n" + _clean(description or "")
    out: dict[str, Extracted] = {}

    def put(key: str, e: Extracted | None) -> None:
        if e is not None:
            out[key] = e

    put("floor_area_sqm", _extract_floor_area(text))
    put("floor_level", _extract_floor_level(text, bullets))
    put("lift", _extract_lift(text))
    put("building_floors", _extract_building_floors(text))
    out.update(_extract_outdoor(text))

    m = _EPC_RE.search(text)
    if m:
        out["epc_rating"] = _mk(m.group(1).upper(), "exact", text, m)
    put("heating", _extract_heating(text))
    put("double_glazing", _bool_present(text, _DOUBLE_GLAZ))
    m = _CT_RE.search(text)
    if m:
        out["council_tax_band"] = _mk(_letter_group(m), "exact", text, m)
    put("bills_included", _extract_bills(text))
    put("pets_allowed", _extract_pets(text))
    put("parking", _extract_parking(text))
    put("bike_storage", _bool_present(text, _BIKE_RE))
    put("concierge", _bool_present(text, _CONCIERGE_RE))
    put("gym_in_building", _extract_gym(text))
    put("washing_machine", _bool_present(text, _WASHER_RE, _APPLIANCE_BLOCK))
    put("dishwasher", _bool_present(text, _DISHWASHER_RE, _APPLIANCE_BLOCK))
    put("kitchen_layout", _extract_kitchen(text))
    put("building_type", _extract_building_type(text))
    put("ensuites", _extract_ensuites(text))
    put("dual_aspect", _bool_present(text, _DUAL_RE))
    put("air_conditioning", _extract_ac(text))
    return out
