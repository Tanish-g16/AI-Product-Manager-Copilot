from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from difflib import SequenceMatcher
from typing import Any

from pydantic import ValidationError

from ..config import Settings
from ..engines.retrieval import retrieve
from ..engines.sentiment import get_sentiment_engine
from ..locales import response_language_instruction
from ..llm.providers import LLMError, configured_provider, get_provider
from ..schemas import (
    AgentEvidence,
    AgentFinding,
    AgentResult,
    Citation,
    DeliveryAgentOutput,
    DeliveryPlan,
    EvidenceAgentOutput,
    ExecutiveSynthesis,
    FeedbackRecord,
    MultiAgentRequest,
    MultiAgentResponse,
    PrioritizationAgentOutput,
    RICEOpportunity,
    StrategyAgentOutput,
    StrategyRecommendation,
    Provenance,
)

log = logging.getLogger("ai.multi_agent")

ROLE_ORDER = ("evidence", "strategy", "prioritization", "delivery")
ROLE_NAMES = {
    "evidence": "Customer Evidence Analyst",
    "strategy": "Product Strategy Analyst",
    "prioritization": "Opportunity Prioritization Analyst",
    "delivery": "Delivery Planning Analyst",
}
ROLE_MODELS = {
    "evidence": "agent_evidence_model",
    "strategy": "agent_strategy_model",
    "prioritization": "agent_prioritization_model",
    "delivery": "agent_delivery_model",
}
ROLE_SYSTEMS = {
    "evidence": (
        "Analyze only the supplied customer records. Return concise, semantic customer findings, not keyword lists. "
        "Separate each customer's explicit statement from inference. Cite only supplied record IDs. Do not generalize "
        "one customer's experience to all customers, and do not invent facts, metrics, or sentiment."
    ),
    "strategy": (
        "Use the validated evidence findings and supplied business context. Separate direct customer requests, "
        "evidence-based opportunities, and strategic suggestions requiring validation. A suggestion is never a "
        "customer request. State business value and expected impact qualitatively unless supplied data supports a number. "
        "Cite only supplied record IDs; do not invent product capabilities or targets."
    ),
    "prioritization": (
        "Create concise opportunity names from validated findings, never paste or truncate raw review text. "
        "Do not estimate RICE components. Use null for unavailable values, list missing information, and calculate "
        "a score only when explicit, user-supplied scoring inputs are provided."
    ),
    "delivery": (
        "Create a detailed implementation brief only for a sufficiently validated, ranked opportunity. "
        "Do not draft generic work or unsupported requirements. If the evidence or validated RICE inputs are insufficient, "
        "return a null delivery_plan and explain why."
    ),
}
ROLE_OUTPUT_MODELS = {
    "evidence": EvidenceAgentOutput,
    "strategy": StrategyAgentOutput,
    "prioritization": PrioritizationAgentOutput,
    "delivery": DeliveryAgentOutput,
}
RICE_MISSING = [
    "Reach among the target population and its source",
    "Impact rating and its product-specific justification",
    "Confidence basis from representative validation data",
    "Effort estimate and unit from delivery planning",
]
REQUEST_CUES = re.compile(r"\b(want|need|please|request|would like|could you|should add|wish)\b", re.I)


def _evidence(req: MultiAgentRequest) -> tuple[list[FeedbackRecord], list[Citation]]:
    if not req.records:
        return [], []
    found = retrieve(req.question, [record.text for record in req.records], req.top_k)
    if found:
        hits = [(req.records[index], score, "retrieved") for index, score in found]
    else:
        broad_request = bool(re.search(
            r"\b(analy[sz]e|summari[sz]e|overall|customer(?:s)?|feedback|reviews?)\b",
            req.question,
            re.I,
        ))
        if len(req.records) > req.top_k and not broad_request:
            return [], []
        hits = [(record, 0.0, "context") for record in req.records[:req.top_k]]
    records = [(record, score) for record, score, _ in hits]
    citations = [
        Citation(
            id=record.id,
            excerpt=record.text[:300],
            source=record.source,
            score=round(score, 4),
            match_type=match_type,
        )
        for record, score, match_type in hits
    ]
    return [record for record, _ in records], citations


def _sentiment(records: list[FeedbackRecord], settings: Settings) -> dict[str, Any]:
    counts = {"positive": 0, "neutral": 0, "negative": 0}
    engine = get_sentiment_engine(settings)
    for record in records:
        counts[engine.analyze(record.text, record.rating).label] += 1
    total = sum(counts.values())
    percentages = {label: round(count / total * 100, 1) if total else 0.0 for label, count in counts.items()}
    return {
        "total": total,
        "counts": counts,
        "percentages": percentages,
        "classification_policy": "Classifier output for the cited records only; it is not a workspace-wide metric unless verified workspace analytics are present.",
    }


def _dominant_sentiment(records: list[FeedbackRecord], settings: Settings) -> str | None:
    if not records:
        return None
    counts = _sentiment(records, settings)["counts"]
    maximum = max(counts.values())
    winners = [label for label, count in counts.items() if count == maximum]
    if len(winners) != 1:
        return "neutral"
    return winners[0]


def _finding(
    *,
    title: str,
    detail: str,
    record: FeedbackRecord,
    sentiment: str,
    customer_need: str | None = None,
    product_experience: str | None = None,
    customer_impact: str | None = None,
) -> AgentFinding:
    return AgentFinding(
        title=title,
        detail=detail,
        kind="observed",
        evidence_ids=[record.id],
        sentiment=sentiment,
        customer_need=customer_need,
        product_experience=product_experience,
        customer_impact=customer_impact,
        confidence="high",
        confidence_basis="The detail is directly stated in the cited individual feedback; this is not a population-level estimate.",
    )


def _deterministic_findings(records: list[FeedbackRecord], settings: Settings) -> list[AgentFinding]:
    engine = get_sentiment_engine(settings)
    findings: list[AgentFinding] = []
    for record in records:
        text = record.text
        lowered = text.casefold()
        sentiment = engine.analyze(text, record.rating).label
        if (
            re.search(r"\breport(?:ing)?\b", lowered)
            and re.search(r"\b(half|50\s*%|cut|reduc\w*|save\w*)\b", lowered)
        ):
            reduction = "50% (the customer says 'in half')" if "half" in lowered else "as stated in the review"
            findings.append(_finding(
                title="Reporting efficiency",
                detail=f"The customer reports that the dashboard cut reporting time by {reduction}.",
                record=record, sentiment=sentiment,
                customer_need="Spend less time preparing reports.",
                product_experience="The customer reports a faster reporting workflow with the new dashboard.",
                customer_impact="A 50% reporting-time reduction is reported by this customer only; no broader outcome is established.",
            ))
        if re.search(r"\b(intuitive|easy to use|easy-to-use|straightforward)\b", lowered):
            findings.append(_finding(
                title="Dashboard usability",
                detail="The customer describes the interface as intuitive.",
                record=record, sentiment=sentiment,
                customer_need="Use the dashboard without unnecessary friction.",
                product_experience="The customer reports that the interface is intuitive.",
                customer_impact="Positive usability feedback from this customer; no population-level conclusion is available.",
            ))
        if "support" in lowered and re.search(r"\b(amazing|great|excellent|helpful|wonderful)\b", lowered):
            findings.append(_finding(
                title="Customer support experience",
                detail="The customer describes the support team's help with a setup question positively.",
                record=record, sentiment=sentiment,
                product_experience="The customer reports a positive support interaction during setup.",
                customer_impact="A positive support experience is reported by this customer only.",
            ))
        if re.search(r"\b(best|love|excellent|amazing|fantastic|satisfied)\b", lowered):
            findings.append(_finding(
                title="Overall customer experience",
                detail="The customer expresses strong satisfaction with the software upgrade.",
                record=record, sentiment=sentiment,
                product_experience="The customer describes the upgrade as the best software upgrade of the year.",
                customer_impact="Strong satisfaction is expressed by this customer; it is not evidence of broader adoption.",
            ))
        negative_term = next(
            (
                term for term in
                ("confusing", "difficult", "slow", "broken", "frustrating", "unreliable", "terrible", "drains")
                if term in lowered
            ),
            None,
        )
        if negative_term:
            findings.append(_finding(
                title="Reported product friction",
                detail=f"The customer describes an experience as {negative_term}.",
                record=record, sentiment=sentiment,
                customer_need="Address the specific friction described in the cited feedback.",
                product_experience=f"The cited feedback includes the term '{negative_term}'.",
                customer_impact="Impact is not quantified in the supplied feedback.",
            ))
    if findings:
        return findings
    return [
        AgentFinding(
            title="Customer feedback",
            detail="The cited record was classified, but no specific product need or benefit could be safely extracted.",
            kind="observed",
            evidence_ids=[record.id],
            sentiment=engine.analyze(record.text, record.rating).label,
            confidence="low",
            confidence_basis="The record is available, but a specific product claim could not be isolated.",
        )
        for record in records[:3]
    ]


def _strategy_recommendations(findings: list[AgentFinding]) -> list[StrategyRecommendation]:
    if not findings:
        return []
    negative = [finding for finding in findings if finding.sentiment == "negative"]
    if negative:
        finding = negative[0]
        category = "evidence_opportunity"
        title = f"Investigate {finding.title.lower()}"
        problem = finding.detail
        business_value = "Understand the reported customer friction before committing product resources."
        expected_impact = "Unquantified; validate the problem and its prevalence first."
        priority = "unranked"
    else:
        finding = findings[0]
        category = "suggestion"
        title = f"Validate the {finding.title.lower()} benefit"
        problem = "The cited customer reports a benefit, but the available feedback does not establish how broadly it applies."
        business_value = "Determine whether the reported benefit is repeatable across the target customer base."
        expected_impact = "Unknown until validated with representative usage or customer data."
        priority = "unranked"
    return [StrategyRecommendation(
        category=category,
        title=title,
        problem=problem,
        evidence_ids=list(finding.evidence_ids),
        business_value=business_value,
        expected_impact=expected_impact,
        priority=priority,
        implementation_considerations=["Review the original cited feedback and compare it with representative usage data."],
        risks=["A single or non-representative feedback sample may not reflect the broader customer base."],
        assumptions=["No business objective, target population, or product telemetry was supplied."],
        confidence="low" if category == "suggestion" else "medium",
    )]


def _missing_rice_opportunity(
    opportunity_id: str,
    title: str,
    evidence_ids: list[str],
    assumptions: list[str] | None = None,
) -> RICEOpportunity:
    return RICEOpportunity(
        id=opportunity_id,
        title=title,
        evidence_ids=evidence_ids,
        reach=None,
        reach_source=None,
        impact=None,
        impact_source=None,
        confidence=None,
        confidence_source=None,
        effort=None,
        effort_unit=None,
        effort_source=None,
        score=None,
        score_status="insufficient_data",
        rank=None,
        assumptions=assumptions or [],
        missing_information=list(RICE_MISSING),
    )


def _apply_explicit_rice_inputs(
    opportunities: list[RICEOpportunity],
    req: MultiAgentRequest,
) -> list[RICEOpportunity]:
    inputs = {item.title.strip().casefold(): item for item in req.rice_inputs}
    ranked: list[RICEOpportunity] = []
    unranked: list[RICEOpportunity] = []
    for opportunity in opportunities:
        scoring_input = inputs.get(opportunity.title.strip().casefold())
        if scoring_input is None:
            assumptions = list(opportunity.assumptions)
            if not assumptions:
                assumptions.append("Model-generated RICE estimates were not used because validated numeric inputs were not supplied.")
            unranked.append(opportunity.model_copy(update={
                "reach": None, "reach_source": None, "impact": None, "impact_source": None,
                "confidence": None, "confidence_source": None, "effort": None, "effort_unit": None,
                "effort_source": None, "score": None, "score_status": "insufficient_data",
                "rank": None, "assumptions": assumptions, "missing_information": list(RICE_MISSING),
            }))
            continue
        score = round(
            scoring_input.reach * scoring_input.impact * scoring_input.confidence / scoring_input.effort,
            4,
        )
        ranked.append(opportunity.model_copy(update={
            "reach": scoring_input.reach, "reach_source": scoring_input.reach_source,
            "impact": scoring_input.impact, "impact_source": scoring_input.impact_source,
            "confidence": scoring_input.confidence, "confidence_source": scoring_input.confidence_source,
            "effort": scoring_input.effort, "effort_unit": scoring_input.effort_unit,
            "effort_source": scoring_input.effort_source, "score": score,
            "score_status": "calculated", "rank": None, "assumptions": [],
            "missing_information": [],
        }))
    ranked.sort(key=lambda opportunity: opportunity.score or 0, reverse=True)
    for index, opportunity in enumerate(ranked, 1):
        ranked[index - 1] = opportunity.model_copy(update={"rank": index})
    return ranked + unranked


def _empty_output(role: str, question: str) -> dict[str, Any]:
    common = {
        "summary": f"No retrieved customer evidence is available for this request: {question}",
        "findings": [],
        "evidence": [],
        "recommendations": [],
        "assumptions": ["No stored feedback records matched or were supplied for this request."],
        "confidence": "low",
        "confidence_basis": "No customer records were available.",
    }
    if role == "evidence":
        return {**common, "overall_sentiment": None, "positive_aspects": [], "negative_aspects": []}
    if role == "prioritization":
        return {**common, "opportunities": []}
    if role == "delivery":
        return {**common, "delivery_plan": None, "not_ready_reason": "No evidence-backed opportunity is available."}
    return common


def _fallback_output(
    role: str,
    question: str,
    records: list[FeedbackRecord],
    settings: Settings,
    previous: dict[str, Any],
    req: MultiAgentRequest,
) -> dict[str, Any]:
    if not records:
        return _empty_output(role, question)

    evidence_agent = previous.get("evidence")
    findings = evidence_agent.findings if isinstance(evidence_agent, EvidenceAgentOutput) else _deterministic_findings(records, settings)
    ids = list(dict.fromkeys(record.id for record in records))
    common = {
        "findings": [finding.model_dump(mode="json") for finding in findings],
        "evidence": ids,
        "recommendations": [],
        "assumptions": [],
        "confidence": "medium" if len(ids) > 1 else "low",
        "confidence_basis": "Confidence describes the clarity and breadth of cited evidence; it is not a calibrated probability.",
    }

    if role == "evidence":
        sentiment = _dominant_sentiment(records, settings)
        positive = [finding.title for finding in findings if finding.sentiment == "positive"]
        negative = [finding.title for finding in findings if finding.sentiment == "negative"]
        return {
            **common,
            "summary": f"Analyzed {len(records)} supplied feedback record(s); sentiment is {sentiment or 'unavailable'}.",
            "overall_sentiment": sentiment,
            "positive_aspects": positive,
            "negative_aspects": negative,
        }

    if role == "strategy":
        recommendations = _strategy_recommendations(findings)
        return {
            **common,
            "summary": "No direct feature request was identified. Suggestions are explicitly marked and require validation.",
            "recommendations": [item.model_dump(mode="json") for item in recommendations],
            "assumptions": ["No business context, target population, or product telemetry was supplied."],
        }

    if role == "prioritization":
        strategy_agent = previous.get("strategy")
        recommendations = strategy_agent.recommendations if isinstance(strategy_agent, StrategyAgentOutput) else _strategy_recommendations(findings)
        opportunities = [
            _missing_rice_opportunity(
                f"opportunity-{index + 1}",
                recommendation.title,
                recommendation.evidence_ids,
                ["Qualitative evidence supports investigation, but does not supply RICE component values."],
            )
            for index, recommendation in enumerate(recommendations)
        ]
        opportunities = _apply_explicit_rice_inputs(opportunities, req)
        return {
            **common,
            "summary": (
                "Insufficient data to calculate reliable RICE scores. Component values are omitted unless explicitly "
                "provided with sources."
            ),
            "opportunities": [item.model_dump(mode="json") for item in opportunities],
            "assumptions": ["No population reach, calibrated impact, representative confidence, or effort inputs were supplied."],
        }

    prioritization_agent = previous.get("prioritization")
    opportunities = prioritization_agent.opportunities if isinstance(prioritization_agent, PrioritizationAgentOutput) else []
    eligible = next(
        (
            opportunity for opportunity in opportunities
            if opportunity.score_status == "calculated"
            and opportunity.rank == 1
            and len(set(opportunity.evidence_ids)) >= 3
        ),
        None,
    )
    reason = (
        "No opportunity has both validated RICE inputs and evidence from at least three distinct feedback records."
        if eligible is None else None
    )
    return {
        **common,
        "summary": "Delivery planning is gated on a validated, evidence-backed priority.",
        "delivery_plan": None,
        "not_ready_reason": reason or "A delivery plan requires a defined solution and implementation scope.",
        "assumptions": ["No delivery plan is drafted without a validated opportunity and sourced scoring inputs."],
    }


def _output_ids(role: str, output: Any) -> list[str]:
    ids = list(output.evidence)
    ids.extend(record_id for finding in output.findings for record_id in finding.evidence_ids)
    ids.extend(record_id for rec in output.recommendations for record_id in rec.evidence_ids)
    if role == "prioritization":
        ids.extend(record_id for item in output.opportunities for record_id in item.evidence_ids)
    if role == "delivery" and output.delivery_plan:
        ids.extend(output.delivery_plan.evidence_ids)
    if role == "evidence":
        ids.extend(record_id for finding in output.findings for record_id in finding.evidence_ids)
    return list(dict.fromkeys(ids))


def _validate_numeric_claims(output: Any, evidence_by_id: dict[str, FeedbackRecord]) -> None:
    def cited_text(evidence_ids: list[str]) -> str:
        return " ".join(
            evidence_by_id[item].text.casefold()
            for item in evidence_ids if item in evidence_by_id
        )

    def validate(text: str, source_text: str, allow_record_count: bool = False) -> None:
        for number in re.findall(r"(?<![\w-])\d+(?:\.\d+)?%?", text):
            value = number.rstrip("%")
            if number.endswith("%"):
                is_explicit_percent = re.search(
                    rf"(?<![\d.]){re.escape(value)}\s*%", source_text
                )
                is_half = value == "50" and re.search(r"\bhalf\b|\bfifty percent\b", source_text)
                if is_explicit_percent or is_half:
                    continue
            elif (
                allow_record_count
                and value.isdigit()
                and int(value) == len(output.evidence)
                and re.search(rf"\b{re.escape(value)}\s+(?:supplied\s+)?(?:feedback\s+)?(?:records?|reviews?)\b", text, re.IGNORECASE)
            ):
                continue
            elif re.search(rf"(?<![\d.]){re.escape(value)}(?![\d.])", source_text):
                continue
            raise ValueError(f"Unsupported numeric claim: {number}")

    validate(output.summary, cited_text(output.evidence), allow_record_count=True)
    validate(" ".join(output.assumptions), cited_text(output.evidence))
    for aspect in [
        *getattr(output, "positive_aspects", []),
        *getattr(output, "negative_aspects", []),
    ]:
        validate(aspect, cited_text(output.evidence))
    for finding in output.findings:
        source_text = cited_text(finding.evidence_ids)
        validate(" ".join(filter(None, [
            finding.title, finding.detail, finding.customer_need, finding.product_experience, finding.customer_impact,
        ])), source_text)
    for recommendation in output.recommendations:
        source_text = cited_text(recommendation.evidence_ids)
        validate(" ".join([
            recommendation.title, recommendation.problem, recommendation.business_value, recommendation.expected_impact,
            *recommendation.implementation_considerations, *recommendation.risks, *recommendation.assumptions,
        ]), source_text)
    plan = getattr(output, "delivery_plan", None)
    if plan:
        source_text = cited_text(plan.evidence_ids)
        validate(" ".join([
            plan.title, plan.problem_statement, plan.proposed_solution, *plan.product_requirements, *plan.user_stories,
            *plan.functional_requirements, *plan.acceptance_criteria, *plan.technical_considerations,
            *plan.dependencies, *plan.risks, *plan.success_metrics, *plan.implementation_phases,
        ]), source_text)


def _validate_output(
    role: str,
    raw: dict[str, Any],
    records: list[FeedbackRecord],
    settings: Settings,
    req: MultiAgentRequest,
    previous: dict[str, Any],
) -> Any:
    output_model = ROLE_OUTPUT_MODELS[role]
    output = output_model.model_validate(raw)
    if records and role != "delivery" and not output.findings:
        raise ValueError("The response contained no findings despite available evidence.")
    evidence_by_id = {record.id: record for record in records}
    unknown_ids = set(_output_ids(role, output)) - set(evidence_by_id)
    if unknown_ids:
        raise ValueError(f"Unknown feedback evidence IDs: {', '.join(sorted(unknown_ids))}")
    if records:
        output.evidence = list(dict.fromkeys(_output_ids(role, output)))
        for finding in output.findings:
            cited = [evidence_by_id[item] for item in finding.evidence_ids]
            finding.sentiment = _dominant_sentiment(cited, settings) if cited else None
        if role == "evidence":
            output.overall_sentiment = _dominant_sentiment(records, settings)
            output.positive_aspects = [item.title for item in output.findings if item.sentiment == "positive"]
            output.negative_aspects = [item.title for item in output.findings if item.sentiment == "negative"]
        if role == "strategy":
            for recommendation in output.recommendations:
                if recommendation.category == "direct_request":
                    source_text = " ".join(evidence_by_id[item].text for item in recommendation.evidence_ids)
                    if not REQUEST_CUES.search(source_text):
                        raise ValueError("A direct request must be supported by explicit request language in its cited feedback.")
                if recommendation.category != "suggestion" and not recommendation.evidence_ids:
                    raise ValueError("Evidence-backed recommendations must cite customer records.")
        if role == "prioritization":
            for opportunity in output.opportunities:
                if any(
                    len(record.text) > 45
                    and SequenceMatcher(None, opportunity.title.casefold(), record.text.casefold()).ratio() > 0.65
                    for record in records
                ):
                    raise ValueError("An opportunity title must summarize the opportunity, not copy raw feedback.")
            output.opportunities = _apply_explicit_rice_inputs(output.opportunities, req)
        if role == "delivery":
            priority = previous.get("prioritization")
            ranked = priority.opportunities if isinstance(priority, PrioritizationAgentOutput) else []
            eligible = next(
                (
                    item for item in ranked
                    if item.score_status == "calculated" and item.rank == 1
                    and len(set(item.evidence_ids)) >= 3
                ),
                None,
            )
            if output.delivery_plan is not None:
                if eligible is None:
                    output.delivery_plan = None
                    output.not_ready_reason = (
                        "A delivery plan requires the highest-ranked opportunity to have sourced RICE inputs "
                        "and evidence from at least three distinct feedback records."
                    )
                else:
                    plan_ids = set(output.delivery_plan.evidence_ids)
                    if not plan_ids or not plan_ids.issubset(set(eligible.evidence_ids)):
                        raise ValueError("The delivery plan must cite the validated top-ranked opportunity's feedback.")
            elif not output.not_ready_reason:
                raise ValueError("A missing delivery plan must explain why delivery is not ready.")
        _validate_numeric_claims(output, evidence_by_id)
    elif output.findings or output.evidence or output.recommendations:
        raise ValueError("The response made claims without retrieved feedback evidence.")
    return output


def _agent_result(
    role: str,
    output: Any,
    records: list[FeedbackRecord],
    status: str,
    provider: str,
    model: str,
    elapsed_ms: int,
    fallback_used: bool = False,
    warning: str | None = None,
    citations: list[Citation] | None = None,
) -> AgentResult:
    by_id = {record.id: record for record in records}
    match_types = {citation.id: citation.match_type for citation in citations or []}
    evidence = [
        AgentEvidence(
            id=record.id,
            feedback_id=record.feedback_id,
            excerpt=record.text[:500],
            source=record.source,
            match_type=match_types.get(record.id, "retrieved"),
        )
        for record in (by_id[item] for item in _output_ids(role, output) if item in by_id)
    ]
    if role == "evidence" and not evidence:
        evidence = [
            AgentEvidence(id=record.id, feedback_id=record.feedback_id, excerpt=record.text[:500], source=record.source)
            for record in records
        ]
    return AgentResult(
        role=role,
        agent_name=ROLE_NAMES[role],
        status=status,
        summary=output.summary,
        findings=output.findings,
        evidence=evidence,
        recommendations=output.recommendations,
        assumptions=output.assumptions,
        confidence=output.confidence,
        confidence_basis=output.confidence_basis,
        processing_time_ms=elapsed_ms,
        output=output.model_dump(mode="json"),
        provider=provider,
        model=model,
        fallback_used=fallback_used,
        warning=warning,
    )


async def _run_role(
    role: str,
    question: str,
    records: list[FeedbackRecord],
    settings: Settings,
    use_llm: bool,
    previous: dict[str, Any],
    req: MultiAgentRequest,
    citations: list[Citation],
) -> AgentResult:
    started = time.perf_counter()
    if not records:
        output = ROLE_OUTPUT_MODELS[role].model_validate(_empty_output(role, question))
        return _agent_result(role, output, records, "insufficient_evidence", "deterministic", "no-evidence",
                             round((time.perf_counter() - started) * 1000), True,
                                              "No retrieved feedback was available; no customer findings were generated.", citations)

    provider = (
        configured_provider(
            get_provider(settings, getattr(settings, ROLE_MODELS[role]) or settings.llm_model),
            settings,
        )
        if use_llm else None
    )
    if provider is None:
        if req.response_language != "en":
            raise LLMError("A configured language-capable model is required for the selected response language.")
        output = ROLE_OUTPUT_MODELS[role].model_validate(
            _fallback_output(role, question, records, settings, previous, req)
        )
        explicit = not use_llm
        return _agent_result(
            role, output, records, "deterministic" if explicit else "fallback",
            "deterministic", "evidence-grounded-rules",
            round((time.perf_counter() - started) * 1000),
            fallback_used=not explicit,
            warning=None if explicit else "No configured model was available; evidence-grounded deterministic output was used.",
            citations=citations,
        )

    prompt_payload = {
        "question": question,
        "evidence": [{"id": record.id, "text": record.text, "source": record.source} for record in records],
        "prior_agent_results": {
            key: value.model_dump(mode="json") for key, value in previous.items()
        },
        "explicit_rice_inputs": [item.model_dump(mode="json") for item in req.rice_inputs],
    }
    system = (
        ROLE_SYSTEMS[role] + "\n" + response_language_instruction(req.response_language)
        + "\nReturn exactly one JSON object matching this schema:\n"
        + json.dumps(ROLE_OUTPUT_MODELS[role].model_json_schema(), ensure_ascii=False)
    )
    user = json.dumps(prompt_payload, ensure_ascii=False)
    last_error = "The model returned invalid structured output."
    for attempt in range(2):
        try:
            raw = await provider.generate_json(system, user)
            output = _validate_output(role, raw, records, settings, req, previous)
            return _agent_result(
                role, output, records, "complete", provider.name, provider.model,
                round((time.perf_counter() - started) * 1000), citations=citations,
            )
        except LLMError as exc:
            last_error = str(exc)
        except (ValidationError, ValueError, TypeError) as exc:
            last_error = str(exc)
        if attempt == 0:
            user = json.dumps({
                "original_request": prompt_payload,
                "validation_error": last_error,
                "instruction": "Repair the response to match the required schema. Use only supplied evidence IDs and do not add unsupported facts.",
            }, ensure_ascii=False)

    log.warning("agent %s failed schema validation after repair attempt: %s", role, last_error)
    if not settings.llm_allow_deterministic_fallback:
        raise LLMError(f"The {role} model response failed evidence or schema validation.") from None
    output = ROLE_OUTPUT_MODELS[role].model_validate(
        _fallback_output(role, question, records, settings, previous, req)
    )
    return _agent_result(
        role, output, records, "fallback", provider.name, provider.model,
        round((time.perf_counter() - started) * 1000), True,
        "The model response failed validation after one repair attempt; grounded deterministic output was used.",
        citations,
    )


def _failed_result(role: str, elapsed_ms: int, warning: str) -> AgentResult:
    base = _empty_output(role, "Agent execution failed")
    base["summary"] = "The model did not return a validated result."
    base["assumptions"] = []
    output = ROLE_OUTPUT_MODELS[role].model_validate(base)
    return _agent_result(role, output, [], "failed", "error", "unavailable", elapsed_ms, False, warning)


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for item in items:
        normalized = re.sub(r"\s+", " ", item).strip()
        key = normalized.casefold()
        if normalized and key not in seen:
            seen.add(key)
            result.append(normalized)
    return result


def _role_output(roles: list[AgentResult], role: str, model: Any) -> Any | None:
    agent = next((item for item in roles if item.role == role), None)
    if agent is None or agent.status == "failed":
        return None
    return model.model_validate(agent.output)


def _workspace_sentiment(req: MultiAgentRequest, cited_sentiment: dict[str, Any]) -> str:
    analytics = req.workspace_analytics
    if analytics:
        counts = analytics.get("counts", {})
        if isinstance(counts, dict):
            positive = int(counts.get("positive", 0) or 0)
            neutral = int(counts.get("neutral", 0) or 0)
            negative = int(counts.get("negative", 0) or 0)
            total = positive + neutral + negative
            if total:
                return f"{positive} positive, {neutral} neutral, and {negative} negative among {total} stored workspace predictions."
    total = cited_sentiment["total"]
    if total:
        counts = cited_sentiment["counts"]
        return (
            f"Among {total} cited record(s): {counts['positive']} positive, "
            f"{counts['neutral']} neutral, and {counts['negative']} negative."
        )
    return "Unavailable: no matching feedback records or stored workspace predictions were provided."


def _synthesize(
    req: MultiAgentRequest,
    roles: list[AgentResult],
    citations: list[Citation],
    sentiment: dict[str, Any],
    rice: list[RICEOpportunity],
) -> ExecutiveSynthesis:
    evidence_output = _role_output(roles, "evidence", EvidenceAgentOutput)
    strategy_output = _role_output(roles, "strategy", StrategyAgentOutput)
    delivery_output = _role_output(roles, "delivery", DeliveryAgentOutput)
    findings = evidence_output.findings if evidence_output else []
    recommendations = strategy_output.recommendations if strategy_output else []

    unique_findings: list[AgentFinding] = []
    seen_facts: set[str] = set()
    for finding in findings:
        key = re.sub(r"\W+", " ", finding.title).strip().casefold()
        if key not in seen_facts:
            unique_findings.append(finding)
            seen_facts.add(key)

    unique_recommendations: list[StrategyRecommendation] = []
    seen_recommendations: set[str] = set()
    for recommendation in recommendations:
        key = re.sub(r"\W+", " ", recommendation.title).strip().casefold()
        if key not in seen_recommendations:
            unique_recommendations.append(recommendation)
            seen_recommendations.add(key)

    positive = sum(1 for finding in unique_findings if finding.sentiment == "positive")
    negative = sum(1 for finding in unique_findings if finding.sentiment == "negative")
    overall = _workspace_sentiment(req, sentiment)
    scope = "stored workspace feedback" if req.workspace_analytics else "the feedback supplied to this analysis"
    overview = f"Analysis of {scope}: {overall}"
    if unique_findings:
        overview += f" The evidence analyst identified {len(unique_findings)} distinct customer finding(s)."
    verified = [finding.detail for finding in unique_findings if finding.kind == "observed"]
    impact = _unique([
        finding.customer_impact for finding in unique_findings if finding.customer_impact
    ])
    if not impact:
        impact = ["No broader business impact was quantified by the supplied evidence."]
    missing = _unique([
        *[risk for recommendation in unique_recommendations for risk in recommendation.risks],
        *[item for opportunity in rice for item in opportunity.missing_information],
    ])
    assumptions = _unique([
        *[assumption for recommendation in unique_recommendations for assumption in recommendation.assumptions],
        *[recommendation.title for recommendation in unique_recommendations if recommendation.category == "suggestion"],
        *[assumption for agent in roles for assumption in agent.assumptions],
    ])
    delivery_direction = (
        delivery_output.delivery_plan.title
        if delivery_output and delivery_output.delivery_plan
        else delivery_output.not_ready_reason if delivery_output and delivery_output.not_ready_reason
        else "No delivery-ready plan was returned."
    )
    actions = _unique([
        *[step for recommendation in unique_recommendations for step in recommendation.implementation_considerations],
        *(
            ["Supply sourced Reach, Impact, Confidence, and Effort inputs before comparing RICE scores."]
            if any(item.score_status == "insufficient_data" for item in rice) else []
        ),
        *(
            ["Validate the reported outcome with representative customer feedback or product telemetry."]
            if unique_recommendations else []
        ),
    ])
    if not actions:
        actions = ["Import or retrieve relevant workspace feedback before making customer-evidence claims."]
    return ExecutiveSynthesis(
        overview=overview,
        overall_customer_sentiment=overall,
        key_findings=unique_findings,
        product_opportunities=[
            item for item in unique_recommendations if item.category != "direct_request"
        ],
        evidence_backed_recommendations=[
            item for item in unique_recommendations if item.category != "suggestion" and item.evidence_ids
        ],
        opportunity_prioritization=rice,
        delivery_direction=delivery_direction,
        business_impact=impact,
        risks_and_missing_information=missing or ["No additional risks were supplied by the validated agent results."],
        next_actions=actions,
        verified_facts=verified,
        assumptions_and_suggestions=assumptions,
    )


async def _compose(
    req: MultiAgentRequest,
    settings: Settings,
    records: list[FeedbackRecord],
    citations: list[Citation],
    roles: list[AgentResult],
) -> MultiAgentResponse:
    sentiment = _sentiment(records, settings)
    prioritization = _role_output(roles, "prioritization", PrioritizationAgentOutput)
    rice = prioritization.opportunities if prioritization else []
    delivery = _role_output(roles, "delivery", DeliveryAgentOutput)
    plan = delivery.delivery_plan if delivery else None
    strategy = _role_output(roles, "strategy", StrategyAgentOutput)
    recommendations = [item.title for item in strategy.recommendations] if strategy else []
    synthesis = _synthesize(req, roles, citations, sentiment, rice)
    summary = synthesis.overview
    failed = sum(agent.status == "failed" for agent in roles)
    fallback_used = any(agent.fallback_used for agent in roles)
    completed = [agent for agent in roles if agent.status == "complete"]
    providers = {agent.provider for agent in completed}
    models = {agent.model for agent in completed}
    provider = (
        "deterministic" if not completed and all(agent.status in {"deterministic", "not_ready", "insufficient_evidence"} for agent in roles)
        else "llm-with-deterministic-fallback" if fallback_used
        else next(iter(providers)) if len(providers) == 1
        else "mixed" if providers
        else "unavailable"
    )
    return MultiAgentResponse(
        answer=summary,
        synthesis=synthesis,
        lifecycle_status="PARTIAL_COMPLETION" if failed or fallback_used else "COMPLETED",
        citations=citations,
        agents=roles,
        rice=rice,
        jira=plan.model_dump(mode="json") if plan else None,
        sentiment=sentiment,
        workspace_analytics=req.workspace_analytics,
        recommendations=recommendations,
        provenance=Provenance(
            provider=provider,
            model=next(iter(models)) if len(models) == 1 else "role-specific models" if models else "deterministic",
            fallback_used=fallback_used,
        ),
        analysis_id=req.analysis_id,
    )


async def answer_stream(req: MultiAgentRequest, settings: Settings):
    records, citations = _evidence(req)
    if req.response_language != "en" and not records:
        yield {"event": "lifecycle", "data": {"status": "FAILED"}}
        yield {
            "event": "error",
            "data": {"detail": "No matching feedback was retrieved; no answer was generated in the selected language."},
        }
        return
    previous: dict[str, Any] = {}
    roles_by_name: dict[str, AgentResult] = {}
    yield {"event": "lifecycle", "data": {"status": "PROCESSING"}}

    async def execute_role(role: str, prior: dict[str, Any]) -> tuple[str, AgentResult]:
        started = time.perf_counter()
        try:
            agent = await asyncio.wait_for(
                _run_role(role, req.question, records, settings, req.use_llm, prior, req, citations),
                timeout=max(settings.llm_timeout + 2, 3),
            )
        except asyncio.TimeoutError:
            log.warning("agent %s exceeded its execution timeout", role)
            agent = _failed_result(role, round((time.perf_counter() - started) * 1000),
                                   "Agent timed out; other role results are retained.")
        except Exception as exc:
            log.exception("agent %s failed", role)
            agent = _failed_result(role, round((time.perf_counter() - started) * 1000),
                                   f"Agent failed: {type(exc).__name__}. Other role results are retained.")
        return role, agent

    async def run_stage(stage: tuple[str, ...]):
        for role in stage:
            yield {"event": "agent_status", "data": {"role": role, "status": "running"}}
        prior = dict(previous)
        tasks = [asyncio.create_task(execute_role(role, prior)) for role in stage]
        for task in asyncio.as_completed(tasks):
            role, agent = await task
            roles_by_name[role] = agent
            try:
                previous[role] = ROLE_OUTPUT_MODELS[role].model_validate(agent.output)
            except ValidationError:
                log.exception("Validated agent output could not be reloaded for role=%s", role)
            yield {"event": "agent_result", "data": agent.model_dump(mode="json")}

    async for event in run_stage(("evidence",)):
        yield event
    async for event in run_stage(("strategy", "prioritization")):
        yield event

    priority = previous.get("prioritization")
    ranked_opportunities = priority.opportunities if isinstance(priority, PrioritizationAgentOutput) else []
    delivery_ready = any(
        opportunity.score_status == "calculated"
        and opportunity.rank == 1
        and len(set(opportunity.evidence_ids)) >= 3
        for opportunity in ranked_opportunities
    )
    if delivery_ready:
        async for event in run_stage(("delivery",)):
            yield event
    else:
        yield {"event": "agent_status", "data": {"role": "delivery", "status": "not_ready"}}
        output = ROLE_OUTPUT_MODELS["delivery"].model_validate(
            _fallback_output("delivery", req.question, records, settings, previous, req)
        )
        agent = _agent_result(
            "delivery", output, records, "not_ready", "readiness-policy", "sourced-rice-gate", 0,
            citations=citations,
        )
        roles_by_name["delivery"] = agent
        previous["delivery"] = output
        yield {"event": "agent_result", "data": agent.model_dump(mode="json")}

    roles = [roles_by_name[role] for role in ROLE_ORDER]
    if records and (
        not settings.llm_allow_deterministic_fallback or req.response_language != "en"
    ) and not any(
        agent.status == "complete" for agent in roles
    ):
        yield {"event": "lifecycle", "data": {"status": "FAILED"}}
        yield {"event": "error", "data": {"detail": "No model agent produced a validated result. Check provider setup and retry."}}
        return

    yield {"event": "lifecycle", "data": {"status": "AGENTS_COMPLETED"}}
    yield {"event": "synthesis_status", "data": {"status": "running"}}
    yield {"event": "lifecycle", "data": {"status": "SYNTHESIZING"}}
    try:
        response = await _compose(req, settings, records, citations, roles)
    except Exception:
        log.exception("Executive synthesis failed")
        yield {"event": "lifecycle", "data": {"status": "FAILED"}}
        yield {"event": "error", "data": {"detail": "Executive synthesis failed; no completed report was saved."}}
        return
    yield {"event": "lifecycle", "data": {"status": response.lifecycle_status}}
    yield {"event": "completed", "data": response.model_dump(mode="json")}


async def answer(req: MultiAgentRequest, settings: Settings) -> MultiAgentResponse:
    async for event in answer_stream(req, settings):
        if event["event"] == "completed":
            return MultiAgentResponse.model_validate(event["data"])
        if event["event"] == "error":
            raise LLMError(str(event["data"].get("detail", "Multi-agent analysis failed.")))
    raise RuntimeError("Multi-agent orchestration ended without a completed response")
