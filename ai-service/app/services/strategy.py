from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from ..config import Settings
from ..llm.providers import LLMError, configured_provider, get_provider
from ..schemas import Citation, Provenance, StrategyReportRequest, StrategyReportResponse

log = logging.getLogger("ai.strategy")

SYSTEM = (
    "Write an executive product strategy report from the supplied aggregate analytics and customer evidence. "
    "Treat analytics as exact workspace-wide facts and individual feedback as examples, not population estimates. "
    "Do not invent metrics, causes, revenue impact, dates, or product capabilities. Separate observed signal from "
    "recommendations and risks. Cite only supplied feedback IDs. Avoid unsupported numeric claims. Return one JSON "
    "object matching the requested fields."
)


class StrategyReportDraft(BaseModel):
    executive_summary: str = Field(min_length=1, max_length=2000)
    customer_signal: list[str] = Field(min_length=1, max_length=12)
    strategic_priorities: list[str] = Field(min_length=1, max_length=12)
    risks: list[str] = Field(min_length=1, max_length=12)
    recommended_next_steps: list[str] = Field(min_length=1, max_length=12)
    cited_ids: list[str] = Field(min_length=1, max_length=20)


def _number_key(value: str) -> Decimal | None:
    try:
        return Decimal(value.rstrip("%")).normalize()
    except InvalidOperation:
        return None


def _validate_numeric_claims(draft: StrategyReportDraft, analytics: dict[str, Any], evidence_text: str) -> None:
    source = json.dumps(analytics, ensure_ascii=False) + " " + evidence_text
    available = {
        number for value in re.findall(r"(?<![\w-])\d+(?:\.\d+)?%?", source)
        if (number := _number_key(value)) is not None
    }
    for text in [
        draft.executive_summary,
        *draft.customer_signal,
        *draft.strategic_priorities,
        *draft.risks,
        *draft.recommended_next_steps,
    ]:
        for value in re.findall(r"(?<![\w-])\d+(?:\.\d+)?%?", text):
            if _number_key(value) not in available:
                raise ValueError(f"Unsupported numeric claim: {value}")


def _prompt_analytics(analytics: dict[str, Any]) -> dict[str, Any]:
    themes = analytics.get("themes", [])
    aspects = analytics.get("aspects", [])
    insights = analytics.get("insights", [])
    trend = analytics.get("trend", {})
    themes = themes if isinstance(themes, list) else []
    aspects = aspects if isinstance(aspects, list) else []
    insights = insights if isinstance(insights, list) else []

    def compact_rows(rows: list[Any], fields: tuple[str, ...], id_fields: tuple[str, ...]) -> list[dict[str, Any]]:
        compact = []
        for item in rows[:8]:
            if not isinstance(item, dict):
                continue
            row = {key: item[key] for key in fields if key in item}
            for key in id_fields:
                if isinstance(item.get(key), list):
                    row[key] = item[key][:10]
            compact.append(row)
        return compact

    return {
        "total": analytics.get("total", 0),
        "received": analytics.get("received", 0),
        "counts": analytics.get("counts", {}),
        "percentages": analytics.get("percentages", {}),
        "classification_policy": analytics.get("classification_policy", ""),
        "themes": compact_rows(themes, ("label", "count", "negative_share"), ("record_ids",)),
        "aspects": compact_rows(aspects, ("aspect", "mentions", "negative", "negative_share"), ("evidence_ids",)),
        "trend": {
            "granularity": trend.get("granularity"),
            "buckets": (trend.get("buckets") or [])[-8:],
        } if isinstance(trend, dict) else {},
        "insights": insights[:8],
        "notes": analytics.get("notes", []),
    }


def _deterministic_report(req: StrategyReportRequest) -> StrategyReportResponse:
    summary = req.analysis.get("summary", {})
    summary = summary if isinstance(summary, dict) else {}
    raw_counts = summary.get("counts", {})
    counts = {
        label: int(raw_counts.get(label, 0))
        for label in ("positive", "neutral", "negative")
    }
    total = sum(counts.values())
    raw_percentages = summary.get("percentages", {}) if isinstance(summary, dict) else {}
    percentages = {
        label: float(raw_percentages.get(label, (counts[label] / total * 100) if total else 0))
        for label in counts
    }
    negative = counts["negative"]
    positive = counts["positive"]
    themes = req.analysis.get("themes", [])
    themes = themes if isinstance(themes, list) else []
    aspects = req.analysis.get("aspects", [])
    aspects = aspects if isinstance(aspects, list) else []
    insights = req.analysis.get("insights", [])
    insights = insights if isinstance(insights, list) else []
    theme_names = [str(item.get("label", "unnamed theme")) for item in themes[:5] if isinstance(item, dict)]
    analytics = {
        "total": total, "counts": counts, "percentages": percentages,
        "classification_policy": summary.get("classification_policy", ""),
        "themes": themes, "aspects": aspects,
        "trend": req.analysis.get("trend", {}),
        "trends": req.analysis.get("trends", {}),
        "insights": insights,
        "received": summary.get("received", len(req.records)),
        "duplicates_removed": summary.get("duplicates_removed", 0),
        "notes": summary.get("notes", []),
    }
    timestamps = [
        record.timestamp.replace(tzinfo=timezone.utc) if record.timestamp and record.timestamp.tzinfo is None else record.timestamp
        for record in req.records if record.timestamp is not None
    ]
    signal = [
        f"{total} feedback records were classified: {counts['positive']} positive, {counts['neutral']} neutral, and {negative} negative.",
        f"Sentiment distribution: {percentages['positive']}% positive, {percentages['neutral']}% neutral, and {percentages['negative']}% negative.",
    ]
    if theme_names:
        signal.append("Leading themes: " + ", ".join(theme_names) + ".")
    return StrategyReportResponse(
        title=req.title,
        executive_summary=(
            f"The workspace contains {total} classified customer records. The strongest immediate signal is "
            f"{'negative' if negative >= positive else 'mixed-to-positive'} sentiment; "
            "validate the highest-impact themes with customers and product telemetry before committing resources."
        ),
        customer_signal=signal,
        strategic_priorities=[
            f"Investigate the highest-volume theme: {theme_names[0]}." if theme_names else "Identify and validate the highest-volume customer theme.",
            "Convert validated customer problems into measurable product opportunities.",
            "Track sentiment and evidence changes after each roadmap milestone.",
        ],
        risks=[
            "Feedback may overrepresent the most vocal customers.",
            "Sentiment describes customer language and does not prove technical root cause.",
        ],
        recommended_next_steps=[
            "Review representative negative and positive evidence.",
            "Estimate reach, impact, confidence, and effort with the product team.",
            "Create a small validation milestone before broad delivery.",
        ],
        provenance=Provenance(provider="deterministic", model="strategy-report"),
        analytics=analytics,
        agent_findings=req.analysis.get("agent_findings", []) if isinstance(req.analysis.get("agent_findings", []), list) else [],
        citations=req.analysis.get("agent_citations", []) if isinstance(req.analysis.get("agent_citations", []), list) else [],
        analysis_id=req.analysis.get("analysis_id") or (req.analysis.get("run") or {}).get("run_id"),
        generated_at=datetime.now(timezone.utc),
        reporting_period={
            "start": min(timestamps) if timestamps else None,
            "end": max(timestamps) if timestamps else None,
        },
    )


async def report(req: StrategyReportRequest, settings: Settings) -> StrategyReportResponse:
    baseline = _deterministic_report(req)
    if not req.use_llm:
        return baseline
    provider = configured_provider(get_provider(settings), settings)
    if provider is None:
        return baseline.model_copy(update={
            "provenance": Provenance(provider="deterministic", model="strategy-report", fallback_used=True),
        })

    evidence = [
        {"id": record.id, "text": record.text[:700], "source": record.source}
        for record in req.records[:20]
    ]
    payload = {
        "title": req.title,
        "analytics": _prompt_analytics(baseline.analytics),
        "saved_agent_findings": (
            req.analysis.get("agent_findings", [])[:8]
            if isinstance(req.analysis.get("agent_findings", []), list) else []
        ),
        "evidence": evidence,
        "required_output_schema": StrategyReportDraft.model_json_schema(),
    }
    try:
        draft = StrategyReportDraft.model_validate(
            await provider.generate_json(SYSTEM, json.dumps(payload, ensure_ascii=False))
        )
        evidence_by_id = {record.id: record for record in req.records}
        cited_ids = list(dict.fromkeys(draft.cited_ids))
        if not set(cited_ids) <= set(evidence_by_id):
            raise ValueError("The model returned unknown feedback citations.")
        cited_text = " ".join(evidence_by_id[item].text for item in cited_ids)
        _validate_numeric_claims(draft, baseline.analytics, cited_text)
        citations_by_id = {citation.id: citation for citation in baseline.citations}
        for record_id in cited_ids:
            record = evidence_by_id[record_id]
            citations_by_id[record_id] = Citation(
                id=record.id,
                excerpt=record.text[:300],
                source=record.source,
                score=1.0,
                match_type="context",
            )
        return baseline.model_copy(update={
            "executive_summary": draft.executive_summary,
            "customer_signal": draft.customer_signal,
            "strategic_priorities": draft.strategic_priorities,
            "risks": draft.risks,
            "recommended_next_steps": draft.recommended_next_steps,
            "citations": list(citations_by_id.values()),
            "provenance": Provenance(provider=provider.name, model=provider.model),
        })
    except (LLMError, ValidationError, ValueError, TypeError) as exc:
        log.warning("LLM strategy report generation failed (%s)", type(exc).__name__)
        if not settings.llm_allow_deterministic_fallback:
            raise LLMError("The configured model failed report validation; no generated report was substituted.") from exc
        return baseline.model_copy(update={
            "provenance": Provenance(provider="deterministic", model="strategy-report", fallback_used=True),
        })
