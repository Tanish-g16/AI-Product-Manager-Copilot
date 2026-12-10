from datetime import date, datetime
from typing import Any, Literal
from pydantic import BaseModel, EmailStr, Field


class AuthPayload(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    role: Literal["user", "analyst"] = "user"


class LoginPayload(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    role: Literal["user", "analyst", "admin"] = "user"


class VerifyLoginPayload(BaseModel):
    challenge_id: str = Field(min_length=20, max_length=128)
    code: str = Field(pattern=r"^\d{6}$")


class OAuthCodePayload(BaseModel):
    code: str = Field(min_length=32, max_length=128)


class ResendLoginPayload(BaseModel):
    challenge_id: str = Field(min_length=20, max_length=128)


class ForgotPasswordPayload(BaseModel):
    email: EmailStr


class ResetPasswordPayload(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    password: str = Field(min_length=8, max_length=128)


class WorkspacePayload(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class WorkspaceFiltersPayload(BaseModel):
    product_id: str | None = Field(default=None, max_length=128)
    source: str | None = Field(default=None, max_length=64)
    sentiment: Literal["positive", "neutral", "negative"] | None = None
    customer_segment: str | None = Field(default=None, max_length=80)
    date_from: date | None = None
    date_to: date | None = None


class AnalystCreatePayload(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    workspace_ids: list[str] = Field(default_factory=list, max_length=50)
    permissions: list[str] = Field(default_factory=list, max_length=50)


class AnalystStatusPayload(BaseModel):
    status: str = Field(pattern=r"^(active|suspended|rejected)$")


class AnalystPermissionsPayload(BaseModel):
    permissions: list[str] = Field(max_length=50)


class AnalystWorkspacesPayload(BaseModel):
    workspace_ids: list[str] = Field(max_length=50)


class ImportConfirmPayload(BaseModel):
    import_id: str = Field(min_length=16, max_length=128)


class WorkspaceOut(WorkspacePayload):
    id: str


class CopilotPayload(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)
    use_llm: bool = True
    response_language: Literal[
        "en", "as", "bn", "brx", "doi", "gu", "hi", "kn", "ks", "kok", "mai",
        "ml", "mni", "mr", "ne", "or", "pa", "sa", "sat", "sd", "ta", "te", "ur",
    ] = "en"
    filters: WorkspaceFiltersPayload | None = None


class MultiAgentPayload(CopilotPayload):
    rice_inputs: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


class WorkspaceAgentPayload(BaseModel):
    trigger_question: str = Field(min_length=3, max_length=1000)
    use_llm: bool = True
    response_language: Literal[
        "en", "as", "bn", "brx", "doi", "gu", "hi", "kn", "ks", "kok", "mai",
        "ml", "mni", "mr", "ne", "or", "pa", "sa", "sat", "sd", "ta", "te", "ur",
    ] = "en"
    filters: WorkspaceFiltersPayload | None = None


class JiraIssuePayload(BaseModel):
    summary: str = Field(min_length=3, max_length=255)
    description: str = Field(min_length=1, max_length=10000)
    issue_type: str = Field(default="Task", min_length=1, max_length=64)
    labels: list[str] = Field(default_factory=list, max_length=20)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=30)
    project_key: str | None = Field(default=None, min_length=2, max_length=20)
    create: bool = False


class PRDPayload(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    opportunity_summary: str = Field(default="", max_length=2000)
    constraints: list[str] = Field(default_factory=list, max_length=20)
    use_llm: bool = True


class UserStoryPayload(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    problem: str = Field(default="", max_length=2000)
    constraints: list[str] = Field(default_factory=list, max_length=20)
    use_llm: bool = True


class ArtifactUpdatePayload(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    content: dict[str, Any]
    expected_version: int = Field(ge=1)


class ArtifactRestorePayload(BaseModel):
    expected_version: int = Field(ge=1)


class DeleteWorkspaceDataPayload(BaseModel):
    confirmation: str = Field(pattern=r"^DELETE ALL WORKSPACE DATA$")


class QualityEvaluationRecord(BaseModel):
    feedback_id: str = Field(min_length=1, max_length=128)
    expected_sentiment: Literal["positive", "neutral", "negative"]
    expected_theme: str | None = Field(default=None, max_length=300)
    expected_aspects: list[str] = Field(default_factory=list, max_length=30)


class QualityEvaluationPayload(BaseModel):
    records: list[QualityEvaluationRecord] = Field(min_length=1, max_length=500)


class RoadmapPayload(BaseModel):
    use_llm: bool = True
    horizons: list[str] = Field(default_factory=lambda: ["Now", "Next", "Later"], min_length=3, max_length=3)
    filters: WorkspaceFiltersPayload | None = None


class StrategyReportPayload(BaseModel):
    title: str = Field(default="Executive product strategy report", max_length=200)
    use_llm: bool = True


class FeedbackOut(BaseModel):
    id: str
    text: str
    source: str
    timestamp: datetime | None = None
    rating: float | None = None
