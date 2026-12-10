"""Sentiment engines.

LexiconSentiment is an additive, rule-based model (works offline). Because the score is a sum of
per-word contributions, its explanation is exact for this model (the same idea as SHAP values for a
linear model). TransformersSentiment is optional; its explanation falls back to the lexicon words.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional, Protocol

from ..config import Settings

TOKEN_RE = re.compile(r"[a-z]+(?:'[a-z]+)?")

POS = set("""good great nice happy satisfied smooth bright sharp comfortable reliable durable sturdy premium worth
recommend recommended helpful easy impressive solid responsive accurate beautiful stylish lightweight crisp clear
affordable value pleased useful convenient friendly prompt secure stable intuitive elegant handy enjoy enjoyed liked
improved better gorgeous lovely wonderful effective efficient genuine safe superior pleasant sleek polished seamless
faster""".split())
STRONG_POS = set("excellent amazing fantastic perfect outstanding superb love loved awesome brilliant flawless best".split())
NEG = set("""bad poor slow laggy lag drain drains draining dies died cracked crack scratched scratch faulty disappointed
disappointing disappointment unhappy uncomfortable flimsy cheap overpriced expensive late delayed delay damaged
missing wrong fake refund complaint problem problems issue issues fail failed fails failure glitch glitchy buggy bug
crash crashes crashed freezes stuck noisy blurry dim bulky annoying frustrating frustrated difficult confusing
unreliable weak worse rude unresponsive leak leaks peeling fading faded overheats overheating dead stopped regret
""".split())
STRONG_NEG = set("terrible awful horrible worst useless garbage junk hate hated defective broken scam fraud disgusting unusable pathetic waste".split())

LEXICON: dict[str, float] = {}
for _w in POS:
    LEXICON[_w] = 1.0
for _w in STRONG_POS:
    LEXICON[_w] = 2.0
for _w in NEG:
    LEXICON[_w] = -1.0
for _w in STRONG_NEG:
    LEXICON[_w] = -2.0

NEGATORS = {"not", "no", "never", "cannot", "without", "hardly", "barely", "neither", "nor"}
INTENSIFIERS = {"very", "really", "extremely", "super", "highly", "totally", "absolutely", "so"}
DAMPENERS = {"slightly", "somewhat", "bit", "little", "fairly"}
CONTRASTS = {"but", "however", "although", "though", "yet"}


def normalize(text: str) -> str:
    return text.lower().replace("\u2019", "'")


def label_from_score(score: float) -> str:
    if score >= 0.15:
        return "positive"
    if score <= -0.15:
        return "negative"
    return "neutral"


@dataclass
class SentimentResult:
    label: str
    score: float  # -1 .. 1
    confidence: float  # heuristic, not a calibrated probability
    contributions: list[tuple[str, float]]  # additive word contributions
    total: float


class SentimentEngine(Protocol):
    name: str

    def analyze(self, text: str, rating: Optional[float] = None) -> SentimentResult: ...


class LexiconSentiment:
    name = "lexicon"

    def analyze(self, text: str, rating: Optional[float] = None) -> SentimentResult:
        tokens = TOKEN_RE.findall(normalize(text))
        has_contrast = any(t in CONTRASTS for t in tokens)
        seen_contrast = False
        contributions: list[tuple[str, float]] = []
        for i, tok in enumerate(tokens):
            if tok in CONTRASTS:
                seen_contrast = True
                continue
            base = LEXICON.get(tok)
            if base is None:
                continue
            val = base
            window = tokens[max(0, i - 3):i]
            if any(w in NEGATORS or w.endswith("n't") for w in window):
                val = -0.8 * val
            prev = tokens[i - 1] if i > 0 else ""
            if prev in INTENSIFIERS:
                val *= 1.5
            elif prev in DAMPENERS:
                val *= 0.6
            if has_contrast:
                val *= 1.25 if seen_contrast else 0.75
            contributions.append((tok, round(val, 4)))
        total = sum(v for _, v in contributions)
        if rating is not None:
            rv = round((rating - 3) / 2 * 1.5, 4)
            contributions.append(("[star rating]", rv))
            total += rv
        score = math.tanh(total / 2.5)
        if contributions:
            confidence = min(1.0, abs(score) * 0.8 + 0.1 * min(len(contributions), 4))
        else:
            confidence = 0.1
        return SentimentResult(label_from_score(score), round(score, 4), round(confidence, 3), contributions, round(total, 4))


class TransformersSentiment:
    """Optional Hugging Face text-classification model (needs requirements-transformers.txt)."""

    name = "transformers"

    def __init__(self, model_name: str):
        if not model_name:
            raise RuntimeError("SENTIMENT_MODEL must be set when SENTIMENT_BACKEND=transformers")
        try:
            from transformers import pipeline  # type: ignore
        except ImportError as exc:
            raise RuntimeError("Install requirements-transformers.txt to use the transformers backend") from exc
        self._pipe = pipeline("text-classification", model=model_name, top_k=None, truncation=True)
        self._lex = LexiconSentiment()

    @staticmethod
    def _map(label: str) -> str:
        l = label.lower()
        if "pos" in l or l.endswith("2") or l.endswith("5") or l.endswith("4"):
            return "positive"
        if "neg" in l or l.endswith("0") or l.endswith("1"):
            return "negative"
        return "neutral"

    def analyze(self, text: str, rating: Optional[float] = None) -> SentimentResult:
        res = self._pipe(text[:2000])
        if res and isinstance(res[0], list):
            res = res[0]
        probs = {"positive": 0.0, "neutral": 0.0, "negative": 0.0}
        for item in res:
            probs[self._map(str(item["label"]))] += float(item["score"])
        score = probs["positive"] - probs["negative"]
        lex = self._lex.analyze(text, rating)
        return SentimentResult(label_from_score(score), round(score, 4), round(max(probs.values()), 3), lex.contributions, lex.total)


LEXICON_ENGINE = LexiconSentiment()


@lru_cache(maxsize=4)
def _build(backend: str, model: str) -> SentimentEngine:
    if backend == "transformers":
        return TransformersSentiment(model)
    return LEXICON_ENGINE


def get_sentiment_engine(settings: Settings) -> SentimentEngine:
    return _build(settings.sentiment_backend, settings.sentiment_model)


def top_words(result: SentimentResult, n: int = 5) -> list[dict]:
    ordered = sorted(result.contributions, key=lambda kv: abs(kv[1]), reverse=True)[:n]
    return [{"token": t, "contribution": v} for t, v in ordered]
