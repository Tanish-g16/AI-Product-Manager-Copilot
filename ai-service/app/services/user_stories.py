from __future__ import annotations

import json
import logging

from pydantic import ValidationError

from ..config import Settings
from ..llm.providers import LLMError, configured_provider, get_provider
from ..schemas import Provenance, UserStory, UserStoryRequest, UserStoryResponse

log = logging.getLogger("ai.user_stories")


SYSTEM = (
    "You are a product requirements analyst. Create development-ready user stories from the supplied evidence. "
    "Use the workspace sentiment distribution and themes to guide which needs to address first, but do not treat "
    "sentiment or automatically generated theme labels as proof of cause. Keep small samples and uncertainty explicit. "
    "Never invent customer evidence. Return JSON with a stories array. Each story must include id, title, story, "
    "user_role, business_value, acceptance_criteria, priority, evidence_ids, dependencies and status."
)


def _template(req: UserStoryRequest) -> list[UserStory]:
    evidence_ids = [item.id for item in req.evidence[:10]]
    title = req.title.strip()
    context = req.workspace_context
    percentages = context.get("percentages", {}) if isinstance(context.get("percentages"), dict) else {}
    focus = context.get("focus_theme") if isinstance(context.get("focus_theme"), dict) else {}
    analyzed = int(context.get("analyzed", 0) or 0)
    negative_share = float(focus.get("negative_share", 0) or 0)
    focus_label = str(focus.get("label") or title)
    sentiment_note = (
        f"Workspace baseline: {percentages.get('positive', 0)}% positive, "
        f"{percentages.get('neutral', 0)}% neutral, {percentages.get('negative', 0)}% negative "
        f"across {analyzed} analyzed records."
        if analyzed else f"Address the customer problem represented by {len(req.evidence)} feedback record(s)."
    )
    if focus:
        sentiment_note += (
            f" Candidate focus '{focus_label}' has {focus.get('count', 0)} records, "
            f"{round(negative_share * 100, 1)}% negative."
        )
    return [UserStory(
        id="story-1",
        title=title,
        story=f"As a product user, I want {title.lower()}, so that I can complete my work with less friction.",
        user_role="Product user",
        business_value=sentiment_note,
        acceptance_criteria=[
            f"Given a product user has access, when they use {title.lower()}, then the expected outcome is visible.",
            "Given invalid or incomplete input, when the user submits it, then a clear validation message is shown.",
            "Given the action succeeds, when the user returns to the workflow, then the result is persisted.",
            f"Track workspace sentiment for '{focus_label}' against the saved baseline without claiming causation.",
        ],
        priority="high" if focus and focus.get("count", 0) >= 3 and negative_share >= 0.5 else "medium",
        evidence_ids=evidence_ids,
        dependencies=list(req.constraints),
    )]


async def generate(req: UserStoryRequest, settings: Settings) -> UserStoryResponse:
    provider = configured_provider(get_provider(settings), settings) if req.use_llm else None
    if provider is not None:
        try:
            prompt = json.dumps({
                "title": req.title,
                "problem": req.problem,
                "constraints": req.constraints,
                "workspace_context": req.workspace_context,
                "evidence": [item.model_dump() for item in req.evidence],
            }, ensure_ascii=False)
            raw = await provider.generate_json(SYSTEM, f"<workspace_evidence>\n{prompt}\n</workspace_evidence>")
            stories = [UserStory.model_validate(item) for item in raw.get("stories", [])]
            valid_ids = {item.id for item in req.evidence}
            if stories and all(set(story.evidence_ids) <= valid_ids for story in stories):
                return UserStoryResponse(
                    stories=stories,
                    provenance=Provenance(provider=provider.name, model=provider.model),
                )
            raise LLMError("The model returned user stories with invalid evidence citations.")
        except (LLMError, ValidationError, ValueError, TypeError) as exc:
            log.warning("LLM user-story generation failed (%s); using deterministic template", type(exc).__name__)
            if not settings.llm_allow_deterministic_fallback:
                raise LLMError("The configured model failed to produce valid, evidence-linked user stories.") from exc
    return UserStoryResponse(
        stories=_template(req),
        provenance=Provenance(provider="template", model="deterministic", fallback_used=provider is not None),
    )
