"""Theme discovery with TF-IDF + KMeans. Labels are automatic keyword hints, not ground truth."""
from __future__ import annotations

import re

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer

from .aspects import ASPECTS

def _product_group(product_id: str | None) -> tuple[str | None, str | None]:
    if not product_id:
        return None, None
    parts = [
        re.sub(r"[^a-z0-9]+", "-", part.casefold()).strip("-")
        for part in re.split(r"[\\/]+", product_id.strip().strip("/\\"))
    ]
    parts = [part for part in parts if part]
    if not parts:
        return None, None
    key = "/".join(parts)
    label = " / ".join(part.replace("-", " ").title() for part in parts)
    return key, label


def _category(text: str) -> str | None:
    tokens = set(re.findall(r"[a-z]+", text.lower()))
    matches = [(name, len(tokens & keywords)) for name, keywords in ASPECTS.items()]
    matches = [(name, count) for name, count in matches if count]
    return max(matches, key=lambda item: (item[1], item[0]))[0] if matches else None


def _single(records: list[tuple[str, str, float]]) -> dict:
    scores = [s for _, _, s in records]
    return {
        "theme_id": "t1", "label": "general feedback", "keywords": ["general feedback"], "count": len(records),
        "avg_sentiment": round(float(np.mean(scores)), 4),
        "negative_share": round(sum(1 for s in scores if s <= -0.15) / len(scores), 4),
        "representative_ids": [r[0] for r in records[:3]], "record_ids": [r[0] for r in records],
        "label_is_auto": True, "category_source": "cluster",
    }


def _cluster_themes(records: list[tuple[str, str, float]], max_themes: int) -> list[dict]:
    n = len(records)
    if n == 0:
        return []
    texts = [t for _, t, _ in records]
    try:
        vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=3000, sublinear_tf=True)
        X = vec.fit_transform(texts)
    except ValueError:  # empty vocabulary (e.g. only stop words)
        return [_single(records)]
    terms = np.array(vec.get_feature_names_out())
    k = 1 if n < 8 else min(max_themes, max(2, n // 10))
    k = max(1, min(k, n))
    if k == 1:
        labels = np.zeros(n, dtype=int)
        centroids = np.asarray(X.mean(axis=0))
    else:
        km = KMeans(n_clusters=k, n_init=10, random_state=42).fit(X)
        labels, centroids = km.labels_, km.cluster_centers_
    out: list[dict] = []
    for c in range(centroids.shape[0]):
        idx = np.where(labels == c)[0]
        if len(idx) == 0:
            continue
        centroid = np.asarray(centroids[c]).ravel()
        sims = np.asarray(X[idx].dot(centroid)).ravel()
        rep = [records[int(idx[j])][0] for j in np.argsort(-sims)[:3]]
        keywords = [str(terms[i]) for i in np.argsort(-centroid)[:3] if centroid[i] > 0] or ["general feedback"]
        scores = [records[int(i)][2] for i in idx]
        categories = [_category(records[int(i)][1]) for i in idx]
        category_counts = {category: categories.count(category) for category in set(categories) if category}
        category = max(category_counts.items(), key=lambda item: (item[1], item[0]))[0] if category_counts else None
        category_is_representative = bool(category and category_counts[category] >= max(1, len(idx) * 0.4))
        out.append({
            "label": category.replace("_", " ").title() if category_is_representative else " / ".join(keywords),
            "keywords": keywords, "count": int(len(idx)),
            "avg_sentiment": round(float(np.mean(scores)), 4),
            "negative_share": round(sum(1 for s in scores if s <= -0.15) / len(scores), 4),
            "representative_ids": rep, "record_ids": [records[int(i)][0] for i in idx],
            "label_is_auto": True, "category_source": "aspect" if category_is_representative else "cluster",
        })
    out.sort(key=lambda t: t["count"], reverse=True)
    for i, t in enumerate(out, 1):
        t["theme_id"] = f"t{i}"
    return out


def build_themes(records: list[tuple[str, str, float]], max_themes: int) -> list[dict]:
    """records: (id, text, sentiment_score)."""
    return _cluster_themes(records, max_themes)


def build_product_groups(
    records: list[tuple[str, str | None, str]],
    themes: list[dict],
) -> list[dict]:
    """Aggregate issue themes and sentiment under each normalized product path."""
    groups: dict[str, dict] = {}
    theme_by_record = {
        record_id: theme["label"]
        for theme in themes
        for record_id in theme.get("record_ids", [])
    }
    for record_id, product_id, sentiment in records:
        key, label = _product_group(product_id)
        if not key or not label:
            continue
        group = groups.setdefault(key, {
            "product_group": key,
            "label": label,
            "count": 0,
            "sentiment_counts": {"positive": 0, "neutral": 0, "negative": 0},
            "themes": {},
        })
        group["count"] += 1
        if sentiment in group["sentiment_counts"]:
            group["sentiment_counts"][sentiment] += 1
        theme_label = theme_by_record.get(record_id, "General feedback")
        theme = group["themes"].setdefault(theme_label, {
            "count": 0,
            "sentiment_counts": {"positive": 0, "neutral": 0, "negative": 0},
        })
        theme["count"] += 1
        if sentiment in theme["sentiment_counts"]:
            theme["sentiment_counts"][sentiment] += 1

    result = []
    for group in groups.values():
        group["themes"] = [
            {
                "label": label,
                "count": values["count"],
                "negative_share": round(values["sentiment_counts"]["negative"] / values["count"], 4),
            }
            for label, values in sorted(group["themes"].items(), key=lambda item: (-item[1]["count"], item[0]))
        ]
        result.append(group)
    return sorted(result, key=lambda group: (-group["count"], group["label"]))
