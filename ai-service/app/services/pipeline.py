"""Shared analysis pipeline used for API-sourced reviews and uploaded datasets alike."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from ..config import Settings
from ..engines.aspects import extract_aspects
from ..engines.sentiment import LEXICON_ENGINE, get_sentiment_engine, top_words
from ..engines.themes import build_product_groups, build_themes
from ..engines.trends import build_trend
from ..schemas import AnalyzeRequest

PIPELINE_VERSION = "1.2.0"


def _confidence(n: int) -> str:
    return "low" if n < 10 else "medium" if n < 30 else "high"


def _percentages(counts: dict[str, int], total: int) -> dict[str, float]:
    tenths = {label: count * 1000 / total if total else 0 for label, count in counts.items()}
    rounded = {label: int(value) for label, value in tenths.items()}
    remainder = 1000 - sum(rounded.values()) if total else 0
    order = sorted(counts, key=lambda label: tenths[label] - rounded[label], reverse=True)
    for label in order[:remainder]:
        rounded[label] += 1
    return {label: value / 10 for label, value in rounded.items()}


def _aspect_rows(per_record: list[tuple[str, list[dict]]]) -> list[dict]:
    agg: dict[str, dict] = {}
    for rid, items in per_record:
        for it in items:
            a = agg.setdefault(it["aspect"], {"positive": 0, "neutral": 0, "negative": 0, "sum": 0.0, "neg_ev": {}, "other_ev": {}})
            a[it["label"]] += 1
            a["sum"] += it["score"]
            bucket = a["neg_ev"] if it["label"] == "negative" else a["other_ev"]
            bucket[rid] = max(bucket.get(rid, 0.0), abs(it["score"]))
    rows = []
    for name, a in agg.items():
        mentions = a["positive"] + a["neutral"] + a["negative"]
        neg_ids = sorted(a["neg_ev"], key=lambda k: -a["neg_ev"][k])
        other_ids = sorted(a["other_ev"], key=lambda k: -a["other_ev"][k])
        rows.append({
            "aspect": name, "mentions": mentions, "positive": a["positive"], "neutral": a["neutral"], "negative": a["negative"],
            "avg_score": round(a["sum"] / mentions, 4), "negative_share": round(a["negative"] / mentions, 4),
            "evidence_ids": neg_ids + other_ids,
        })
    rows.sort(key=lambda r: r["mentions"], reverse=True)
    return rows


def _insights(aspects: list[dict], themes: list[dict], buckets: list[dict]) -> list[dict]:
    out: list[dict] = []
    worst = sorted(aspects, key=lambda a: (-a["negative"], -a["mentions"]))
    for a in worst:
        if a["mentions"] >= 3 and a["negative_share"] >= 0.4:
            out.append({
                "type": "observed",
                "title": f"{a['aspect'].title()}: {round(a['negative_share'] * 100)}% of mentions are negative",
                "detail": f"{a['negative']} of {a['mentions']} mentions of {a['aspect']} express negative sentiment. This shows what customers said, not the technical cause.",
                "evidence_ids": a["evidence_ids"], "confidence": _confidence(a["mentions"]),
            })
        if len(out) >= 3:
            break
    risky = [t for t in themes if t["count"] >= 3 and t["negative_share"] >= 0.5]
    if risky:
        t = max(risky, key=lambda t: t["count"] * t["negative_share"])
        out.append({
            "type": "inferred", "title": f"Theme '{t['label']}' leans negative",
            "detail": f"{t['count']} reviews grouped by similarity, {round(t['negative_share'] * 100)}% negative. The label is automatic; review the examples before relying on it.",
            "evidence_ids": t["record_ids"], "confidence": _confidence(t["count"]),
        })
    if len(buckets) >= 2:
        last, prev = buckets[-1], buckets[-2]
        delta = round(last["positive_pct"] - prev["positive_pct"], 1)
        if abs(delta) >= 10:
            low = last["low_confidence"] or prev["low_confidence"]
            out.append({
                "type": "observed", "title": f"Positive share {'rose' if delta > 0 else 'fell'} {abs(delta)} points",
                "detail": f"From {prev['bucket']} ({prev['positive_pct']}%) to {last['bucket']} ({last['positive_pct']}%)." + (" Small sample in at least one period; treat as uncertain." if low else ""),
                "evidence_ids": [], "confidence": "low" if low else "medium",
            })
    return out


def analyze(req: AnalyzeRequest, settings: Settings) -> dict:
    engine = get_sentiment_engine(settings)
    seen_keys: set[str] = set()
    seen_ids: set[str] = set()
    kept = []
    dups = 0
    for r in req.records:
        text = r.text[: settings.max_text_chars]
        key = hashlib.sha256(f"{text.lower()}|{r.source}|{r.product_id or ''}".encode()).hexdigest()
        if key in seen_keys or r.id in seen_ids:
            dups += 1
            continue
        seen_keys.add(key)
        seen_ids.add(r.id)
        kept.append((r, text))

    counts = {"positive": 0, "neutral": 0, "negative": 0}
    rec_rows: list[dict] = []
    per_record_aspects: list[tuple[str, list[dict]]] = []
    theme_input: list[tuple[str, str, float]] = []
    trend_input = []
    score_sum = 0.0
    for r, text in kept:
        res = engine.analyze(text, r.rating)
        counts[res.label] += 1
        score_sum += res.score
        rec_rows.append({
            "id": r.id, "feedback_id": r.feedback_id, "label": res.label, "score": res.score,
            "confidence": res.confidence, "top_words": top_words(res, 3),
        })
        per_record_aspects.append((r.id, extract_aspects(text, LEXICON_ENGINE)))
        theme_input.append((r.id, text, res.score))
        if r.timestamp is not None:
            trend_input.append((r.timestamp, res.label, res.score))

    total = len(kept)
    aspects = _aspect_rows(per_record_aspects)
    themes = build_themes(theme_input, req.max_themes)
    theme_by_record = {
        record_id: {"theme": theme["label"], "theme_id": theme["theme_id"], "category_source": theme.get("category_source", "cluster")}
        for theme in themes
        for record_id in theme.get("record_ids", [])
    }
    product_groups = build_product_groups(
        [(r.id, r.product_id, rec_rows[index]["label"]) for index, (r, _) in enumerate(kept)],
        themes,
    )
    for row in rec_rows:
        row.update(theme_by_record.get(row["id"], {"theme": "General feedback", "theme_id": "t1", "category_source": "fallback"}))
    buckets = build_trend(trend_input, req.granularity, req.min_bucket_size)
    trends = {
        granularity: build_trend(trend_input, granularity, req.min_bucket_size)
        for granularity in ("day", "week", "month")
    }
    notes = []
    if total < 30:
        notes.append("Small sample: results are indicative only.")
    if dups:
        notes.append(f"{dups} duplicate record(s) were ignored.")

    return {
        "run": {
            "run_id": uuid.uuid4().hex, "pipeline_version": PIPELINE_VERSION, "sentiment_backend": engine.name,
            "sentiment_model": settings.sentiment_model if engine.name == "transformers" else None,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "params": {"granularity": req.granularity, "max_themes": req.max_themes, "min_bucket_size": req.min_bucket_size},
        },
        "summary": {
            "received": len(req.records), "analyzed": total, "duplicates_removed": dups, "counts": counts,
            "percentages": _percentages(counts, total),
            "avg_score": round(score_sum / total, 4) if total else 0,
            "classification_policy": "Every analyzed record is assigned to positive, neutral, or negative by the configured engine's net polarity. Mixed wording is neutral when the net score falls within the engine's neutral range.",
            "notes": notes,
        },
        "records": rec_rows if req.include_records else [],
        "aspects": aspects, "themes": themes, "product_groups": product_groups,
        "evidence_ids_complete": True, "trends": trends,
        "trend": {"granularity": req.granularity, "buckets": buckets, "records_without_date": total - len(trend_input)},
        "insights": _insights(aspects, themes, buckets),
    }
