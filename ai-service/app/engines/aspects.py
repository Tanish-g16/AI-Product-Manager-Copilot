"""Keyword-based aspect extraction with clause-level sentiment (a transparent baseline)."""
from __future__ import annotations

import re

from .sentiment import TOKEN_RE, LexiconSentiment, normalize

ASPECTS: dict[str, set[str]] = {
    "battery": {"battery", "charge", "charging", "charger", "backup", "drain", "drains", "draining"},
    "display": {"display", "screen", "brightness", "resolution", "amoled", "touchscreen"},
    "performance": {"performance", "speed", "lag", "laggy", "hangs", "freezes", "processor"},
    "durability": {"durable", "durability", "strap", "cracked", "crack", "scratch", "scratched", "broke", "broken", "sturdy", "flimsy", "build"},
    "comfort": {"comfort", "comfortable", "fit", "size", "lightweight", "wear"},
    "price": {"price", "cost", "expensive", "cheap", "value", "worth", "money", "affordable", "overpriced"},
    "delivery": {"delivery", "shipping", "shipped", "arrived", "courier", "late", "delayed"},
    "packaging": {"packaging", "packed", "box", "package", "sealed"},
    "support": {"support", "service", "warranty", "refund", "replacement"},
    "software": {"app", "software", "update", "firmware", "bug", "setup", "pairing", "interface"},
    "camera": {"camera", "photo", "photos", "picture", "video"},
    "sound": {"sound", "audio", "speaker", "volume", "microphone", "mic"},
    "connectivity": {"bluetooth", "wifi", "connection", "connectivity", "signal"},
}
CLAUSE_SPLIT = re.compile(r"[.!?;\n]+|\b(?:but|however|although|though)\b", re.IGNORECASE)


def extract_aspects(text: str, lexicon: LexiconSentiment) -> list[dict]:
    found_all: list[dict] = []
    for clause in CLAUSE_SPLIT.split(text):
        clause = clause.strip()
        if not clause:
            continue
        tokens = set(TOKEN_RE.findall(normalize(clause)))
        matched = [a for a, kws in ASPECTS.items() if tokens & kws]
        if not matched:
            continue
        res = lexicon.analyze(clause)
        for aspect in matched:
            found_all.append({"aspect": aspect, "label": res.label, "score": res.score, "snippet": clause[:200]})
    return found_all
