from __future__ import annotations

import json
import logging

from pydantic import BaseModel, Field, ValidationError

from ..config import Settings
from ..llm.providers import LLMError, configured_provider, get_provider
from ..schemas import Provenance, RoadmapItem, RoadmapOpportunity, RoadmapRequest, RoadmapResponse

log = logging.getLogger("ai.roadmap")

SYSTEM = (
    "Write concise roadmap milestone and rationale text for the supplied, already-ranked opportunities. "
    "Use only the supplied titles, scores, evidence counts, dependencies, and validation status. Do not invent "
    "customer facts, metrics, estimates, dates, owners, or commitments. Preserve the supplied IDs exactly. "
    "Return one JSON object with an items array; each item must contain only id, milestone, and rationale."
)


class RoadmapTextItem(BaseModel):
    id: str
    milestone: str = Field(min_length=1, max_length=240)
    rationale: str = Field(min_length=1, max_length=700)


class RoadmapTextDraft(BaseModel):
    items: list[RoadmapTextItem] = Field(min_length=1, max_length=200)


def _ordered_items(req: RoadmapRequest) -> list[tuple[RoadmapOpportunity, str]]:
    ordered = sorted(req.opportunities, key=lambda item: (-item.score, -item.evidence_count, item.title))
    return [
        (opportunity, req.horizons[min(index // 3, len(req.horizons) - 1)])
        for index, opportunity in enumerate(ordered)
    ]


async def plan(req: RoadmapRequest, settings: Settings) -> RoadmapResponse:
    ordered = _ordered_items(req)
    provider = configured_provider(get_provider(settings), settings) if req.use_llm else None
    generated: dict[str, RoadmapTextItem] = {}
    if provider is not None:
        payload = {
            "opportunities": [
                {
                    "id": item.id,
                    "title": item.title,
                    "horizon": horizon,
                    "score": item.score,
                    "evidence_count": item.evidence_count,
                    "dependencies": item.dependencies,
                    "validation_status": item.validation_status,
                }
                for item, horizon in ordered
            ],
        }
        try:
            draft = RoadmapTextDraft.model_validate(
                await provider.generate_json(SYSTEM, json.dumps(payload, ensure_ascii=False))
            )
            expected_ids = {item.id for item, _ in ordered}
            actual_ids = [item.id for item in draft.items]
            if len(actual_ids) != len(expected_ids) or set(actual_ids) != expected_ids:
                raise ValueError("The model returned missing, duplicate, or unknown opportunity IDs.")
            generated = {item.id: item for item in draft.items}
        except (LLMError, ValidationError, ValueError, TypeError) as exc:
            log.warning("LLM roadmap generation failed (%s)", type(exc).__name__)
            if not settings.llm_allow_deterministic_fallback:
                raise LLMError("The configured model failed to produce a valid roadmap.") from exc

    items = []
    for opportunity, horizon in ordered:
        text = generated.get(opportunity.id)
        items.append(RoadmapItem(
            id=opportunity.id,
            title=opportunity.title,
            horizon=horizon,
            milestone=text.milestone if text else f"{horizon}: validate and deliver {opportunity.title}",
            rationale=text.rationale if text else (
                f"Ranked by score {opportunity.score:.2f} with {opportunity.evidence_count} supporting record(s)."
            ),
            evidence_count=opportunity.evidence_count,
            score=opportunity.score,
            evidence_ids=opportunity.evidence_ids,
            dependencies=opportunity.dependencies,
            input_sources=opportunity.input_sources,
            validation_status=opportunity.validation_status,
        ))
    provider_name = provider.name if generated and provider else "deterministic"
    model_name = provider.model if generated and provider else "ranked-roadmap-policy"
    fallback_used = req.use_llm and not generated
    return RoadmapResponse(
        items=items,
        milestones=[item.milestone for item in items],
        provenance=Provenance(provider=provider_name, model=model_name, fallback_used=fallback_used),
    )
