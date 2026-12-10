from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

Label = Literal["positive", "neutral", "negative"]
ResponseLanguage = Literal[
    "en", "as", "bn", "brx", "doi", "gu", "hi", "kn", "ks", "kok", "mai",
    "ml", "mni", "mr", "ne", "or", "pa", "sa", "sat", "sd", "ta", "te", "ur",
]


class FeedbackRecord(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    feedback_id: Optional[str] = Field(default=None, max_length=128)
    text: str
    source: str = Field(default="unknown", max_length=64)
    timestamp: Optional[datetime] = None
    rating: Optional[float] = Field(default=None, ge=1, le=5)
    product_id: Optional[str] = Field(default=None, max_length=128)

    @field_validator("text")
    @classmethod
    def _text_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("text must not be blank")
        return v


class AnalyzeRequest(BaseModel):
    records: list[FeedbackRecord] = Field(min_length=1)
    granularity: Literal["day", "week", "month"] = "week"
    max_themes: int = Field(default=5, ge=1, le=12)
    min_bucket_size: int = Field(default=10, ge=1)
    include_records: bool = True


class AnalyzeResponse(BaseModel):
    run: dict[str, Any]
    summary: dict[str, Any]
    records: list[dict[str, Any]]
    aspects: list[dict[str, Any]]
    themes: list[dict[str, Any]]
    product_groups: list[dict[str, Any]] = Field(default_factory=list)
    evidence_ids_complete: bool = False
    trend: dict[str, Any]
    trends: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    insights: list[dict[str, Any]]


class RetrieveRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    records: list[FeedbackRecord] = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)


class ExplainItem(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    rating: Optional[float] = Field(default=None, ge=1, le=5)


class ExplainRequest(BaseModel):
    items: list[ExplainItem] = Field(min_length=1, max_length=50)


class OpportunityInput(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=300)
    reach: float = Field(ge=0)
    impact: float = Field(gt=0, le=3)
    confidence: float = Field(ge=0, le=1)
    effort: float = Field(gt=0)
    assumptions: list[str] = Field(default_factory=list)
    input_sources: dict[str, str] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)


class ScoringCriterion(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,31}$")
    label: str = Field(min_length=1, max_length=80)
    weight: float = Field(gt=0)
    scale_max: float = Field(gt=0, default=5)


class ScoringFramework(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    criteria: list[ScoringCriterion] = Field(min_length=1, max_length=12)


class ScoreRequest(BaseModel):
    opportunities: list[OpportunityInput] = Field(min_length=1, max_length=200)
    framework: ScoringFramework | None = None


class EvidenceItem(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=5000)
    source: str = Field(default="unknown", max_length=64)
    sentiment: Optional[Label] = None


class PRDRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    opportunity_summary: str = Field(default="", max_length=2000)
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=50)
    workspace_context: dict[str, Any] = Field(default_factory=dict)
    constraints: list[str] = Field(default_factory=list, max_length=20)
    use_llm: bool = True


class PRDEvidenceRef(BaseModel):
    id: str
    excerpt: str
    source: str = "unknown"
    sentiment: Optional[Label] = None


class PRDDraft(BaseModel):
    title: str
    problem: str = Field(min_length=1)
    evidence: list[PRDEvidenceRef] = Field(default_factory=list)
    target_users: list[str] = Field(default_factory=list)
    goals: list[str] = Field(default_factory=list)
    non_goals: list[str] = Field(default_factory=list)
    proposed_solution: str = Field(min_length=1)
    requirements: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    success_metrics: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


class Provenance(BaseModel):
    provider: str
    model: str
    fallback_used: bool = False


class PRDResponse(BaseModel):
    prd: PRDDraft
    provenance: Provenance


class CopilotRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    records: list[FeedbackRecord] = Field(default_factory=list)
    top_k: int = Field(default=5, ge=1, le=10)
    use_llm: bool = True
    user_role: Literal["user", "analyst", "admin"] = "user"
    response_language: ResponseLanguage = "en"


class Citation(BaseModel):
    id: str
    excerpt: str
    source: str = "unknown"
    score: float
    match_type: Literal["retrieved", "context"] = "retrieved"


class CopilotResponse(BaseModel):
    answer: str
    citations: list[Citation]
    abstained: bool
    provenance: Provenance


class RICEScoringInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    reach: float = Field(ge=0)
    reach_source: str = Field(min_length=1, max_length=300)
    impact: float = Field(gt=0, le=3)
    impact_source: str = Field(min_length=1, max_length=300)
    confidence: float = Field(ge=0, le=1)
    confidence_source: str = Field(min_length=1, max_length=300)
    effort: float = Field(gt=0)
    effort_unit: str = Field(min_length=1, max_length=40)
    effort_source: str = Field(min_length=1, max_length=300)


class MultiAgentRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    records: list[FeedbackRecord] = Field(default_factory=list)
    top_k: int = Field(default=8, ge=1, le=20)
    use_llm: bool = True
    user_role: Literal["user", "analyst", "admin"] = "user"
    response_language: ResponseLanguage = "en"
    analysis_id: Optional[str] = None
    rice_inputs: list[RICEScoringInput] = Field(default_factory=list, max_length=50)
    workspace_analytics: dict[str, Any] | None = None


ConfidenceLevel = Literal["high", "medium", "low"]
FindingKind = Literal["observed", "inferred", "suggestion"]


class AgentEvidence(BaseModel):
    id: str
    feedback_id: str | None = None
    excerpt: str
    source: str = "unknown"
    match_type: Literal["retrieved", "context"] = "retrieved"


class AgentFinding(BaseModel):
    title: str
    detail: str
    kind: FindingKind
    evidence_ids: list[str] = Field(default_factory=list)
    sentiment: Label | None = None
    customer_need: str | None = None
    product_experience: str | None = None
    customer_impact: str | None = None
    confidence: ConfidenceLevel = "low"
    confidence_basis: str = "Not calibrated; based on clarity and amount of cited evidence."


class StrategyRecommendation(BaseModel):
    category: Literal["direct_request", "evidence_opportunity", "suggestion"]
    title: str
    problem: str
    evidence_ids: list[str] = Field(default_factory=list)
    business_value: str
    expected_impact: str
    priority: Literal["high", "medium", "low", "unranked"] = "unranked"
    implementation_considerations: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    confidence: ConfidenceLevel = "low"


class RICEOpportunity(BaseModel):
    id: str
    title: str
    evidence_ids: list[str] = Field(default_factory=list)
    reach: float | None
    reach_source: str | None
    impact: float | None
    impact_source: str | None
    confidence: float | None
    confidence_source: str | None
    effort: float | None
    effort_unit: str | None
    effort_source: str | None
    score: float | None
    score_status: Literal["calculated", "insufficient_data"]
    rank: int | None
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)


class DeliveryPlan(BaseModel):
    title: str
    problem_statement: str
    evidence_ids: list[str]
    proposed_solution: str
    product_requirements: list[str]
    user_stories: list[str]
    functional_requirements: list[str]
    acceptance_criteria: list[str]
    technical_considerations: list[str]
    dependencies: list[str]
    risks: list[str]
    success_metrics: list[str]
    implementation_phases: list[str]


class AgentOutputBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=2000)
    findings: list[AgentFinding]
    evidence: list[str]
    recommendations: list[StrategyRecommendation]
    assumptions: list[str]
    confidence: ConfidenceLevel
    confidence_basis: str = Field(min_length=1, max_length=500)


class EvidenceAgentOutput(AgentOutputBase):
    overall_sentiment: Label | None
    positive_aspects: list[str]
    negative_aspects: list[str]


class StrategyAgentOutput(AgentOutputBase):
    pass


class PrioritizationAgentOutput(AgentOutputBase):
    opportunities: list[RICEOpportunity]


class DeliveryAgentOutput(AgentOutputBase):
    delivery_plan: DeliveryPlan | None
    not_ready_reason: str | None


class AgentResult(BaseModel):
    role: str
    agent_name: str
    summary: str
    findings: list[AgentFinding]
    evidence: list[AgentEvidence]
    recommendations: list[StrategyRecommendation]
    assumptions: list[str]
    confidence: ConfidenceLevel
    confidence_basis: str
    processing_time_ms: int = Field(ge=0)
    output: dict[str, Any]
    provider: str
    model: str
    fallback_used: bool = False
    status: Literal["complete", "deterministic", "fallback", "failed", "insufficient_evidence", "not_ready"]
    warning: Optional[str] = None


class ExecutiveSynthesis(BaseModel):
    overview: str
    overall_customer_sentiment: str
    key_findings: list[AgentFinding]
    product_opportunities: list[StrategyRecommendation]
    evidence_backed_recommendations: list[StrategyRecommendation]
    opportunity_prioritization: list[RICEOpportunity]
    delivery_direction: str
    business_impact: list[str]
    risks_and_missing_information: list[str]
    next_actions: list[str]
    verified_facts: list[str]
    assumptions_and_suggestions: list[str]


class MultiAgentResponse(BaseModel):
    answer: str
    synthesis: ExecutiveSynthesis
    lifecycle_status: Literal["SYNTHESIZING", "COMPLETED", "PARTIAL_COMPLETION", "FAILED"] = "SYNTHESIZING"
    persisted_at: datetime | None = None
    citations: list[Citation] = Field(default_factory=list)
    agents: list[AgentResult]
    rice: list[RICEOpportunity] = Field(default_factory=list)
    jira: dict[str, Any] | None = None
    sentiment: dict[str, Any] = Field(default_factory=dict)
    workspace_analytics: dict[str, Any] | None = None
    recommendations: list[str] = Field(default_factory=list)
    provenance: Provenance
    analysis_id: Optional[str] = None


class JiraIssueRequest(BaseModel):
    summary: str = Field(min_length=3, max_length=255)
    description: str = Field(min_length=1, max_length=10000)
    issue_type: str = Field(default="Task", min_length=1, max_length=64)
    labels: list[str] = Field(default_factory=list, max_length=20)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=30)
    project_key: str | None = Field(default=None, min_length=2, max_length=20)
    create: bool = False


class UserStoryRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    problem: str = Field(default="", max_length=2000)
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=50)
    workspace_context: dict[str, Any] = Field(default_factory=dict)
    constraints: list[str] = Field(default_factory=list, max_length=20)
    use_llm: bool = True


class UserStory(BaseModel):
    id: str
    title: str
    story: str
    user_role: str
    business_value: str
    acceptance_criteria: list[str] = Field(min_length=1)
    priority: str = "medium"
    evidence_ids: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    status: str = "draft"


class UserStoryResponse(BaseModel):
    stories: list[UserStory]
    provenance: Provenance


class RoadmapOpportunity(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=300)
    score: float = 0
    evidence_count: int = Field(default=0, ge=0)
    evidence_ids: list[str] = Field(default_factory=list, max_length=1000)
    dependencies: list[str] = Field(default_factory=list)
    input_sources: dict[str, str] = Field(default_factory=dict)
    validation_status: str = "provisional"


class RoadmapRequest(BaseModel):
    opportunities: list[RoadmapOpportunity] = Field(min_length=1, max_length=200)
    horizons: list[str] = Field(default_factory=lambda: ["Now", "Next", "Later"], min_length=3, max_length=3)
    use_llm: bool = True


class RoadmapItem(BaseModel):
    id: str
    title: str
    horizon: str
    milestone: str
    rationale: str
    evidence_count: int
    score: float
    evidence_ids: list[str] = Field(default_factory=list, max_length=1000)
    dependencies: list[str] = Field(default_factory=list)
    input_sources: dict[str, str] = Field(default_factory=dict)
    validation_status: str = "provisional"
    owner: str = ""
    status: Literal["backlog", "planned", "in_progress", "done", "blocked"] = "planned"
    target_date: Optional[str] = None
    success_metric: str = ""
    baseline_metric: str = ""
    actual_result: str = ""
    outcome_status: Literal["not_measured", "in_progress", "achieved", "missed"] = "not_measured"
    jira_url: str = ""


class RoadmapResponse(BaseModel):
    items: list[RoadmapItem]
    milestones: list[str]
    provenance: Provenance


class StrategyReportRequest(BaseModel):
    title: str = Field(default="Executive product strategy report", max_length=200)
    records: list[FeedbackRecord] = Field(min_length=1, max_length=20000)
    analysis: dict[str, Any] = Field(default_factory=dict)
    use_llm: bool = True


class StrategyReportResponse(BaseModel):
    title: str
    executive_summary: str
    customer_signal: list[str]
    strategic_priorities: list[str]
    risks: list[str]
    recommended_next_steps: list[str]
    provenance: Provenance
    analytics: dict[str, Any] = Field(default_factory=dict)
    agent_findings: list[AgentResult] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    analysis_id: Optional[str] = None
    generated_at: Optional[datetime] = None
    reporting_period: dict[str, Optional[datetime]] = Field(default_factory=dict)
