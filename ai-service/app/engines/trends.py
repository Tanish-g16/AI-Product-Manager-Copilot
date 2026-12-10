from __future__ import annotations

from datetime import datetime, timezone


def bucket_key(dt: datetime, granularity: str) -> str:
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    if granularity == "day":
        return dt.strftime("%Y-%m-%d")
    if granularity == "month":
        return f"{dt.year:04d}-{dt.month:02d}"
    iso = dt.isocalendar()
    return f"{iso[0]:04d}-W{iso[1]:02d}"


def build_trend(items: list[tuple[datetime, str, float]], granularity: str, min_bucket_size: int) -> list[dict]:
    """items: (timestamp, label, score). Buckets smaller than min_bucket_size are flagged low confidence."""
    groups: dict[str, list[tuple[str, float]]] = {}
    for ts, label, score in items:
        groups.setdefault(bucket_key(ts, granularity), []).append((label, score))
    buckets = []
    for key in sorted(groups):
        rows = groups[key]
        n = len(rows)
        pos = sum(1 for l, _ in rows if l == "positive")
        neg = sum(1 for l, _ in rows if l == "negative")
        buckets.append({
            "bucket": key, "count": n,
            "positive_pct": round(100 * pos / n, 1), "negative_pct": round(100 * neg / n, 1),
            "avg_score": round(sum(s for _, s in rows) / n, 4),
            "low_confidence": n < min_bucket_size,
        })
    return buckets
