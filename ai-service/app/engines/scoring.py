from __future__ import annotations

from ..schemas import OpportunityInput, ScoringFramework


def rice(o: OpportunityInput) -> float:
    return (o.reach * o.impact * o.confidence) / o.effort


def score_opportunities(items: list[OpportunityInput], framework: ScoringFramework | None = None) -> list[dict]:
    if framework is not None:
        return _weighted_score(items, framework)
    rows = []
    for o in items:
        warnings = []
        missing_sources = [key for key in ("reach", "impact", "confidence", "effort") if not o.input_sources.get(key, "").strip()]
        if o.confidence < 0.5:
            warnings.append("Low confidence: treat this rank as tentative.")
        if o.assumptions:
            warnings.append(f"Score relies on {len(o.assumptions)} stated assumption(s).")
        if missing_sources:
            warnings.append(f"Input source not provided for: {', '.join(missing_sources)}.")
        warnings.append("Calculated score is provisional; source notes are user-provided and not independently verified.")
        if o.dependencies:
            warnings.append("Has dependencies that may override score order.")
        rows.append({
            "id": o.id, "title": o.title, "score": round(rice(o), 4),
            "components": {"reach": o.reach, "impact": o.impact, "confidence": o.confidence, "effort": o.effort},
            "formula": "reach * impact * confidence / effort",
            "assumptions": o.assumptions, "input_sources": o.input_sources,
            "validation_status": "provisional", "dependencies": o.dependencies, "warnings": warnings,
        })
    rows.sort(key=lambda r: r["score"], reverse=True)
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def _weighted_score(items: list[OpportunityInput], framework: ScoringFramework) -> list[dict]:
    total_weight = sum(criterion.weight for criterion in framework.criteria)
    rows = []
    for opportunity in items:
        values = {
            "reach": opportunity.reach,
            "impact": opportunity.impact,
            "confidence": opportunity.confidence,
            "effort": opportunity.effort,
        }
        weighted = 0.0
        missing = []
        components = {}
        for criterion in framework.criteria:
            raw = values.get(criterion.key, 0.0)
            if criterion.key not in values:
                missing.append(criterion.key)
            normalized = max(0.0, min(float(raw) / criterion.scale_max, 1.0))
            weighted += normalized * criterion.weight
            components[criterion.key] = raw
        score = weighted / total_weight if total_weight else 0.0
        warnings = ["Custom framework scores are normalized to a 0–1 range."]
        if missing:
            warnings.append(f"Missing criteria treated as zero: {', '.join(missing)}.")
        if opportunity.assumptions:
            warnings.append(f"Score relies on {len(opportunity.assumptions)} stated assumption(s).")
        warnings.append("Calculated score is provisional; source notes are user-provided and not independently verified.")
        if opportunity.dependencies:
            warnings.append("Has dependencies that may override score order.")
        rows.append({
            "id": opportunity.id,
            "title": opportunity.title,
            "score": round(score, 4),
            "components": components,
            "formula": f"weighted normalized score ({framework.name})",
            "framework": framework.model_dump(),
            "assumptions": opportunity.assumptions,
            "input_sources": opportunity.input_sources,
            "validation_status": "provisional",
            "dependencies": opportunity.dependencies,
            "warnings": warnings,
        })
    rows.sort(key=lambda row: row["score"], reverse=True)
    for index, row in enumerate(rows, 1):
        row["rank"] = index
    return rows
