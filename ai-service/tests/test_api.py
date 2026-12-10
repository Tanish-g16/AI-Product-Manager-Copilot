import asyncio
import json
import pathlib
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm.providers import LLMError
from app.main import app
from app.schemas import RICEScoringInput
from app.services import multi_agent
from integration.ai_client import AIServiceClient, AIServiceError

SAMPLE = json.loads((pathlib.Path(__file__).parent.parent / "sample_data" / "sample_request.json").read_text())
H = {"X-API-Key": "test-key"}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("AI_SERVICE_API_KEY", "test-key")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("LLM_ALLOW_DETERMINISTIC_FALLBACK", "true")
    monkeypatch.setenv("SENTIMENT_BACKEND", "lexicon")
    monkeypatch.delenv("MAX_RECORDS", raising=False)
    with TestClient(app) as c:
        yield c


class FakeProvider:
    name, model = "fake", "fake-1"

    def __init__(self, payload=None, error=False):
        self.payload, self.error = payload, error

    async def generate_json(self, system, user):
        if self.error:
            raise LLMError("boom")
        return self.payload


def test_health_needs_no_key(client):
    assert client.get("/health").json()["status"] == "ok"


def test_auth_required(client):
    assert client.post("/v1/analyze", json=SAMPLE).status_code == 401
    assert client.post("/v1/analyze", json=SAMPLE, headers={"X-API-Key": "nope"}).status_code == 401
    assert client.get("/v1/info", headers=H).status_code == 200


def test_analyze_sample(client):
    r = client.post("/v1/analyze", json=SAMPLE, headers=H)
    assert r.status_code == 200, r.text
    d = r.json()
    s = d["summary"]
    assert s["received"] == 81 and s["analyzed"] == 80 and s["duplicates_removed"] == 1
    assert sum(s["counts"].values()) == s["analyzed"]
    assert sum(s["percentages"].values()) == 100
    assert any(a["aspect"] == "battery" for a in d["aspects"])
    ids = {x["id"] for x in SAMPLE["records"]}
    for a in d["aspects"]:
        assert set(a["evidence_ids"]) <= ids
    assert d["themes"] and d["trend"]["buckets"]
    assert set(d["trends"]) == {"day", "week", "month"}
    assert d["trends"]["day"]
    assert d["run"]["pipeline_version"]


def test_analyze_returns_product_path_rollups(client):
    response = client.post("/v1/analyze", json={"records": [
        {"id": "earbud-1", "text": "The earbuds disconnect during calls.", "product_id": "/case/earbuds"},
        {"id": "earbud-2", "text": "The earbud case will not charge.", "product_id": "case/earbuds"},
        {"id": "phone-1", "text": "The screen is easy to read.", "product_id": "/phone"},
    ]}, headers=H)

    assert response.status_code == 200, response.text
    groups = response.json()["product_groups"]
    assert [group["label"] for group in groups] == ["Case / Earbuds", "Phone"]
    assert [group["count"] for group in groups] == [2, 1]
    assert sum(theme["count"] for theme in groups[0]["themes"]) == 2


def test_roadmap_preserves_evidence_and_execution_defaults(client):
    response = client.post("/v1/roadmap/plan", headers=H, json={
        "use_llm": False,
        "opportunities": [{
            "id": "theme-1", "title": "Improve delivery", "score": 2.5,
            "evidence_count": 2, "evidence_ids": ["feedback-1", "feedback-2"],
            "input_sources": {"reach": "workspace evidence", "impact": "reviewed estimate"},
        }],
    })

    assert response.status_code == 200, response.text
    item = response.json()["items"][0]
    assert item["evidence_ids"] == ["feedback-1", "feedback-2"]
    assert item["status"] == "planned"
    assert item["owner"] == ""


def test_analyze_validation_and_limits(client, monkeypatch):
    assert client.post("/v1/analyze", json={"records": []}, headers=H).status_code == 422
    assert client.post("/v1/analyze", json={"records": [{"id": "1", "text": "  "}]}, headers=H).status_code == 422
    monkeypatch.setenv("MAX_RECORDS", "2")
    assert client.post("/v1/analyze", json=SAMPLE, headers=H).status_code == 413


def test_single_tiny_record_and_no_dates(client):
    body = {"records": [{"id": "a", "text": "the"}]}
    r = client.post("/v1/analyze", json=body, headers=H)
    assert r.status_code == 200
    assert r.json()["trend"]["records_without_date"] == 1


def test_positive_negative_neutral_and_mixed_feedback(client):
    body = {"records": [
        {"id": "positive", "text": "Excellent and helpful"},
        {"id": "negative", "text": "Terrible and broken"},
        {"id": "neutral", "text": "The package arrived on Tuesday"},
        {"id": "mixed", "text": "Good but slightly slow"},
    ]}
    response = client.post("/v1/analyze", json=body, headers=H)
    assert response.status_code == 200, response.text
    labels = {item["id"]: item["label"] for item in response.json()["records"]}
    assert labels == {
        "positive": "positive",
        "negative": "negative",
        "neutral": "neutral",
        "mixed": "neutral",
    }


def test_explain_negation_and_contributions(client):
    body = {"items": [{"text": "The battery is not good"}, {"text": "The screen is not bad"}, {"text": "Excellent, I love it"}]}
    res = client.post("/v1/explain", json=body, headers=H).json()["results"]
    assert res[0]["label"] == "negative"
    assert res[1]["label"] == "positive"
    assert res[2]["label"] == "positive" and res[2]["contributions"]


def test_score_ranking(client):
    body = {"opportunities": [
        {"id": "a", "title": "A", "reach": 1000, "impact": 1, "confidence": 0.5, "effort": 10},
        {"id": "b", "title": "B", "reach": 3000, "impact": 2, "confidence": 0.8, "effort": 20, "assumptions": ["x"]},
    ]}
    ranked = client.post("/v1/opportunities/score", json=body, headers=H).json()["ranked"]
    assert [r["id"] for r in ranked] == ["b", "a"] and ranked[0]["score"] == 240.0 and ranked[0]["rank"] == 1
    bad = {"opportunities": [{"id": "a", "title": "A", "reach": 1, "impact": 1, "confidence": 0.5, "effort": 0}]}
    assert client.post("/v1/opportunities/score", json=bad, headers=H).status_code == 422


PRD_BODY = {"title": "Battery endurance", "evidence": [
    {"id": "r1", "text": "Battery drains quickly", "source": "Amazon", "sentiment": "negative"},
    {"id": "r2", "text": "Needs charging twice a day", "sentiment": "negative"}]}


def test_prd_template(client):
    d = client.post("/v1/prd", json=PRD_BODY, headers=H).json()
    assert d["provenance"]["provider"] == "template" and d["prd"]["evidence"][0]["id"] == "r1"
    assert d["prd"]["assumptions"]


def test_prd_template_uses_workspace_sentiment_and_labels_citations(client):
    body = {
        **PRD_BODY,
        "workspace_context": {
            "analyzed": 10,
            "counts": {"positive": 2, "neutral": 1, "negative": 7},
            "percentages": {"positive": 20, "neutral": 10, "negative": 70},
            "focus_theme": {"label": "Battery endurance", "count": 5, "negative_share": 0.8},
        },
    }
    response = client.post("/v1/prd", json=body, headers=H)
    assert response.status_code == 200, response.text
    result = response.json()["prd"]
    assert "70% negative" in result["problem"]
    assert result["evidence"][0]["sentiment"] == "negative"


def test_user_story_template_prioritizes_negative_workspace_theme(client):
    body = {
        "title": "Improve battery endurance",
        "problem": "Customers report short battery life.",
        "evidence": [{"id": "r1", "text": "Battery drains quickly", "sentiment": "negative"}],
        "workspace_context": {
            "analyzed": 10,
            "counts": {"positive": 2, "neutral": 1, "negative": 7},
            "percentages": {"positive": 20, "neutral": 10, "negative": 70},
            "focus_theme": {"label": "Battery endurance", "count": 5, "negative_share": 0.8},
        },
    }
    response = client.post("/v1/user-stories", json=body, headers=H)
    assert response.status_code == 200, response.text
    story = response.json()["stories"][0]
    assert story["priority"] == "high"
    assert "70% negative" in story["business_value"]
    assert story["evidence_ids"] == ["r1"]


def test_prd_llm_success_and_fallback(client, monkeypatch):
    good = {"problem": "P", "proposed_solution": "S", "goals": ["g"], "evidence": [{"id": "fake", "excerpt": "x"}]}
    monkeypatch.setattr("app.services.prd.get_provider", lambda s: FakeProvider(good))
    d = client.post("/v1/prd", json=PRD_BODY, headers=H).json()
    assert d["provenance"]["provider"] == "fake" and d["prd"]["evidence"][0]["id"] == "r1"  # evidence is never LLM-written
    monkeypatch.setattr("app.services.prd.get_provider", lambda s: FakeProvider(error=True))
    d = client.post("/v1/prd", json=PRD_BODY, headers=H).json()
    assert d["provenance"]["fallback_used"] is True
    monkeypatch.setattr("app.services.prd.get_provider", lambda s: FakeProvider({"problem": "", "proposed_solution": ""}))
    assert client.post("/v1/prd", json=PRD_BODY, headers=H).json()["provenance"]["provider"] == "template"


def test_copilot_answer_and_abstain(client, monkeypatch):
    recs = SAMPLE["records"][:40]
    d = client.post("/v1/copilot/query", json={"question": "What do customers say about battery?", "records": recs}, headers=H).json()
    assert not d["abstained"] and d["citations"] and "battery" in d["citations"][0]["excerpt"].lower()
    d = client.post("/v1/copilot/query", json={"question": "quantum chromodynamics lattice", "records": recs}, headers=H).json()
    assert d["abstained"] is True and d["citations"] == []
    first = recs[0]["id"]
    monkeypatch.setattr("app.services.copilot.get_provider",
                        lambda s: FakeProvider({"answer": "Fine", "cited_ids": ["not-real"]}))
    d = client.post("/v1/copilot/query", json={"question": "battery", "records": recs}, headers=H).json()
    assert d["provenance"]["fallback_used"] is True  # invalid citations are rejected
    assert first


def test_copilot_prompt_uses_selected_response_language(client, monkeypatch):
    class CapturingProvider(FakeProvider):
        system = ""

        async def generate_json(self, system, user):
            self.system = system
            return await super().generate_json(system, user)

    provider = CapturingProvider({"answer": "வாடிக்கையாளர் மின்கலத்தைப் பற்றி கூறினார்.", "cited_ids": ["battery-1"]})
    monkeypatch.setattr("app.services.copilot.get_provider", lambda _settings: provider)
    response = client.post("/v1/copilot/query", headers=H, json={
        "question": "What do customers say about battery life?",
        "response_language": "ta",
        "records": [{"id": "battery-1", "text": "Battery life is poor and drains quickly."}],
    })

    assert response.status_code == 200, response.text
    assert response.json()["answer"] == "வாடிக்கையாளர் மின்கலத்தைப் பற்றி கூறினார்."
    assert "Tamil" in provider.system
    assert "record IDs" in provider.system
    assert client.post("/v1/copilot/query", headers=H, json={
        "question": "What do customers say?",
        "response_language": "xx",
        "records": [{"id": "battery-1", "text": "Battery life is poor."}],
    }).status_code == 422


def test_non_english_copilot_does_not_use_english_fallback(client, monkeypatch):
    monkeypatch.setattr("app.services.copilot.get_provider", lambda _settings: None)
    response = client.post("/v1/copilot/query", headers=H, json={
        "question": "What do customers say about battery life?",
        "response_language": "ta",
        "use_llm": False,
        "records": [{"id": "battery-1", "text": "Battery life is poor and drains quickly."}],
    })

    assert response.status_code == 502
    assert "language-capable model" in response.json()["detail"]


def test_multi_agent_prompt_uses_selected_response_language(monkeypatch):
    from app.config import get_settings

    class CapturingProvider:
        name, model = "capture", "capture-1"
        system = ""

        async def generate_json(self, system, _user):
            self.system = system
            return multi_agent._fallback_output(
                "evidence", "Analyze the customer feedback.", records, get_settings(), {}, request
            )

    records = [multi_agent.FeedbackRecord(id="review-1", text="The battery drains quickly.")]
    request = multi_agent.MultiAgentRequest(
        question="Analyze the customer feedback.",
        records=records,
        response_language="ta",
    )
    provider = CapturingProvider()
    monkeypatch.setattr("app.services.multi_agent.get_provider", lambda *_args: provider)

    agent = asyncio.run(multi_agent._run_role(
        "evidence", request.question, records, get_settings(), True, {}, request, []
    ))

    assert agent.status == "complete"
    assert "Tamil" in provider.system
    assert "record IDs" in provider.system


def test_multi_agent_returns_four_structured_outputs(client):
    response = client.post(
        "/v1/multi-agent/query",
        json={"question": "What should we improve for customers?", "records": SAMPLE["records"][:10]},
        headers=H,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    agents = {agent["role"]: agent for agent in result["agents"]}
    assert set(agents) == {"evidence", "strategy", "prioritization", "delivery"}
    assert agents["evidence"]["summary"]
    assert agents["evidence"]["findings"]
    assert agents["evidence"]["evidence"]
    assert agents["strategy"]["recommendations"]
    assert agents["prioritization"]["output"]["opportunities"]
    assert agents["delivery"]["output"]["delivery_plan"] is None
    assert result["synthesis"]["key_findings"]
    assert result["lifecycle_status"] == "PARTIAL_COMPLETION"


def test_multi_agent_deterministic_outputs_use_retrieved_feedback(client):
    record = {"id": "battery-1", "text": "Battery drains quickly and the device is terrible."}
    response = client.post(
        "/v1/multi-agent/query",
        json={"question": "Why is battery life a problem?", "records": [record], "use_llm": False},
        headers=H,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    agents = {agent["role"]: agent for agent in result["agents"]}
    assert result["sentiment"]["total"] == 1
    assert result["sentiment"]["counts"]["negative"] == 1
    assert agents["evidence"]["findings"][0]["evidence_ids"] == ["battery-1"]
    assert agents["strategy"]["recommendations"][0]["evidence_ids"] == ["battery-1"]
    assert agents["delivery"]["output"]["delivery_plan"] is None
    assert "1 cited record" in result["answer"]
    assert "No workspace feedback matched" not in result["answer"]


def test_exact_positive_dashboard_review_is_grounded_and_not_overprioritized(client):
    text = (
        "I've been using the new dashboard for a week now, and it has cut my reporting time in half. "
        "The interface is super intuitive, and the customer support team was amazing when I had a quick "
        "setup question. Best software upgrade we've made all year!"
    )
    response = client.post(
        "/v1/multi-agent/query",
        json={
            "question": "Analyze this customer feedback",
            "records": [{"id": "dashboard-review-1", "feedback_id": "mongo-feedback-1", "text": text}],
            "workspace_analytics": {"analyzed": 1, "counts": {"positive": 1, "neutral": 0, "negative": 0}},
            "use_llm": False,
        },
        headers=H,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["sentiment"]["counts"] == {"positive": 1, "neutral": 0, "negative": 0}
    evidence_agent = next(item for item in result["agents"] if item["role"] == "evidence")
    findings = {item["title"]: item for item in evidence_agent["findings"]}
    assert set(findings) >= {
        "Reporting efficiency", "Dashboard usability", "Customer support experience", "Overall customer experience",
    }
    assert "50%" in findings["Reporting efficiency"]["detail"]
    assert findings["Dashboard usability"]["sentiment"] == "positive"
    assert findings["Customer support experience"]["evidence_ids"] == ["dashboard-review-1"]
    assert all(item["evidence_ids"] == ["dashboard-review-1"] for item in findings.values())
    assert evidence_agent["evidence"][0]["feedback_id"] == "mongo-feedback-1"
    strategy = next(item for item in result["agents"] if item["role"] == "strategy")
    assert not any(item["category"] == "direct_request" for item in strategy["recommendations"])
    prioritization = next(item for item in result["agents"] if item["role"] == "prioritization")
    opportunity = prioritization["output"]["opportunities"][0]
    assert opportunity["score"] is None
    assert opportunity["score_status"] == "insufficient_data"
    assert opportunity["title"] != text and len(opportunity["title"]) < 100
    assert "30%" not in json.dumps(result)
    assert "mobile app" not in json.dumps(result).lower()
    delivery = next(item for item in result["agents"] if item["role"] == "delivery")
    assert delivery["output"]["delivery_plan"] is None
    assert "three distinct feedback records" in delivery["output"]["not_ready_reason"]
    assert result["synthesis"]["overall_customer_sentiment"].startswith("1 positive")


def test_rice_uses_only_sourced_explicit_inputs_and_applies_formula():
    opportunity = multi_agent._missing_rice_opportunity(
        "reporting", "Reporting efficiency", ["feedback-1"], []
    )
    request = multi_agent.MultiAgentRequest(
        question="Rank the validated opportunities",
        rice_inputs=[RICEScoringInput(
            title="Reporting efficiency",
            reach=100,
            reach_source="Workspace adoption report, Q2",
            impact=2,
            impact_source="Product impact scale agreed by the team",
            confidence=0.8,
            confidence_source="Validated in a representative customer study",
            effort=4,
            effort_unit="person-weeks",
            effort_source="Engineering estimate, planning review",
        )],
    )

    scored = multi_agent._apply_explicit_rice_inputs([opportunity], request)[0]
    missing = multi_agent._apply_explicit_rice_inputs(
        [opportunity], multi_agent.MultiAgentRequest(question="Rank the opportunity")
    )[0]

    assert scored.score == 40
    assert scored.score_status == "calculated"
    assert scored.rank == 1
    assert scored.reach_source == "Workspace adoption report, Q2"
    assert missing.score is None
    assert missing.score_status == "insufficient_data"
    assert missing.rank is None


def test_numeric_finding_must_be_supported_by_its_own_citations():
    records = {
        "reporting": multi_agent.FeedbackRecord(id="reporting", text="Reporting time was cut in half."),
        "support": multi_agent.FeedbackRecord(id="support", text="The support team was helpful."),
    }

    def output(cited_ids):
        return SimpleNamespace(
            summary="Analyzed 2 feedback records.",
            evidence=["reporting", "support"],
            assumptions=[],
            findings=[multi_agent.AgentFinding(
                title="50% reporting-time reduction",
                detail="The customer says reporting time was cut by 50%.",
                kind="observed",
                evidence_ids=cited_ids,
            )],
            recommendations=[],
            delivery_plan=None,
        )

    multi_agent._validate_numeric_claims(output(["reporting"]), records)
    with pytest.raises(ValueError, match="Unsupported numeric claim"):
        multi_agent._validate_numeric_claims(output(["support"]), records)


def test_invalid_agent_output_gets_one_repair_attempt(monkeypatch):
    class RepairProvider:
        name, model = "repair-test", "repair-test-1"

        def __init__(self):
            self.calls = 0

        async def generate_json(self, _system, _user):
            self.calls += 1
            if self.calls == 1:
                return {"findings": "invalid"}
            return {
                "summary": "The cited feedback reports battery drain.",
                "findings": [{
                    "title": "Battery drain",
                    "detail": "The customer reports battery drain.",
                    "kind": "observed",
                    "evidence_ids": ["battery-1"],
                    "sentiment": "negative",
                    "confidence": "high",
                    "confidence_basis": "The cited customer statement is direct.",
                }],
                "evidence": ["battery-1"],
                "recommendations": [],
                "assumptions": [],
                "confidence": "high",
                "confidence_basis": "One direct customer statement.",
                "overall_sentiment": "negative",
                "positive_aspects": [],
                "negative_aspects": ["Battery drain"],
            }

    provider = RepairProvider()
    monkeypatch.setattr("app.services.multi_agent.get_provider", lambda *_args: provider)
    record = multi_agent.FeedbackRecord(id="battery-1", text="Battery drains too quickly.")
    request = multi_agent.MultiAgentRequest(
        question="Analyze this battery feedback",
        records=[record],
        use_llm=True,
    )

    result = asyncio.run(multi_agent._run_role(
        "evidence", request.question, request.records, multi_agent.Settings(), True, {}, request, [],
    ))

    assert provider.calls == 2
    assert result.status == "complete"
    assert result.findings[0].evidence_ids == ["battery-1"]


def test_multi_agent_falls_back_when_role_output_is_empty(client, monkeypatch):
    monkeypatch.setattr("app.services.multi_agent.get_provider", lambda *_: FakeProvider({}))
    response = client.post(
        "/v1/multi-agent/query",
        json={
            "question": "What should we improve for customers?",
            "records": [{"id": "r1", "text": "Battery life is terrible and drains quickly."}],
            "use_llm": True,
        },
        headers=H,
    )
    assert response.status_code == 200, response.text
    agents = {agent["role"]: agent for agent in response.json()["agents"]}
    assert set(agents) == {"evidence", "strategy", "prioritization", "delivery"}
    assert all(agents[role]["fallback_used"] for role in ("evidence", "strategy", "prioritization"))
    assert all(agents[role]["status"] == "fallback" for role in ("evidence", "strategy", "prioritization"))
    assert agents["delivery"]["status"] == "not_ready"
    assert agents["prioritization"]["output"]["opportunities"]


def test_multi_agent_stream_reports_live_status_and_structured_results(client):
    response = client.post(
        "/v1/multi-agent/query/stream",
        json={"question": "What should we improve for customers?", "records": SAMPLE["records"][:10]},
        headers=H,
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = {}
    for frame in response.text.strip().split("\n\n"):
        lines = frame.splitlines()
        event = next(line[7:] for line in lines if line.startswith("event: "))
        data = json.loads(next(line[6:] for line in lines if line.startswith("data: ")))
        events.setdefault(event, []).append(data)
    assert len(events["agent_status"]) == 4
    assert len(events["agent_result"]) == 4
    completed = events["completed"][0]
    assert len(completed["agents"]) == 4
    assert all(agent["processing_time_ms"] >= 0 for agent in completed["agents"])
    assert completed["analysis_id"] is None
    assert [event["status"] for event in events["lifecycle"]] == [
        "PROCESSING", "AGENTS_COMPLETED", "SYNTHESIZING", "PARTIAL_COMPLETION",
    ]


def test_multi_agent_stream_keeps_other_roles_when_one_fails(client, monkeypatch):
    original = multi_agent._run_role

    async def fail_strategy(role, *args, **kwargs):
        if role == "strategy":
            raise RuntimeError("agent failure")
        return await original(role, *args, **kwargs)

    monkeypatch.setattr("app.services.multi_agent._run_role", fail_strategy)
    response = client.post(
        "/v1/multi-agent/query/stream",
        json={"question": "What should we improve for customers?"},
        headers=H,
    )
    frames = [frame for frame in response.text.strip().split("\n\n") if frame.startswith("event: completed")]
    data = json.loads(next(line[6:] for line in frames[0].splitlines() if line.startswith("data: ")))
    agents = {agent["role"]: agent for agent in data["agents"]}
    assert agents["strategy"]["status"] == "failed"
    assert agents["strategy"]["warning"]
    assert all(agents[role]["status"] == "insufficient_evidence" for role in ("evidence", "prioritization"))
    assert agents["delivery"]["status"] == "not_ready"


def test_evidence_agent_cannot_return_unknown_feedback_ids(client, monkeypatch):
    payload = {"findings": ["Battery life is a recurring complaint."],
               "sentiment_summary": "Negative", "cited_ids": ["unknown-id"]}
    monkeypatch.setattr("app.services.multi_agent.get_provider", lambda *_: FakeProvider(payload))
    response = client.post(
        "/v1/multi-agent/query",
        json={"question": "What do customers say about battery life?", "records": SAMPLE["records"][:5]},
        headers=H,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    evidence_agent = next(agent for agent in result["agents"] if agent["role"] == "evidence")
    valid_ids = {citation["id"] for citation in result["citations"]}
    assert {item["id"] for item in evidence_agent["evidence"]} <= valid_ids
    assert evidence_agent["warning"]


def test_strategy_report_uses_supplied_prediction_statistics(client):
    body = {
        "title": "Verified report",
        "records": [{"id": "r1", "text": "Great product", "rating": 5}],
        "analysis": {
            "analysis_id": "analysis-1",
            "summary": {
                "counts": {"positive": 2, "neutral": 1, "negative": 1},
                "percentages": {"positive": 50.0, "neutral": 25.0, "negative": 25.0},
                "classification_policy": "net score",
            },
            "themes": [{"label": "battery", "count": 3}],
        },
        "use_llm": False,
    }
    response = client.post("/v1/reports/strategy", json=body, headers=H)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["analytics"]["total"] == 4
    assert report["analytics"]["counts"] == {"positive": 2, "neutral": 1, "negative": 1}
    assert sum(report["analytics"]["percentages"].values()) == 100
    assert report["analysis_id"] == "analysis-1"
    assert report["generated_at"]


def test_llm_endpoints_require_a_provider_when_fallback_is_disabled(client, monkeypatch):
    monkeypatch.setenv("LLM_ALLOW_DETERMINISTIC_FALLBACK", "false")
    response = client.post("/v1/prd", json=PRD_BODY, headers=H)
    assert response.status_code == 503
    assert "Configure LLM_PROVIDER" in response.json()["detail"]


def test_invalid_model_output_is_not_replaced_when_fallback_is_disabled(client, monkeypatch):
    monkeypatch.setenv("LLM_ALLOW_DETERMINISTIC_FALLBACK", "false")
    monkeypatch.setattr("app.services.prd.get_provider", lambda *_: FakeProvider({"problem": "", "proposed_solution": ""}))
    response = client.post("/v1/prd", json=PRD_BODY, headers=H)
    assert response.status_code == 502
    assert "no template was substituted" in response.json()["detail"]


def test_roadmap_uses_provider_text_but_preserves_ranked_inputs(client, monkeypatch):
    monkeypatch.setattr("app.services.roadmap.get_provider", lambda *_: FakeProvider({
        "items": [
            {"id": "a", "milestone": "Validate the first opportunity", "rationale": "Highest supplied score."},
            {"id": "b", "milestone": "Explore the second opportunity", "rationale": "Lower supplied score."},
        ],
    }))
    response = client.post("/v1/roadmap/plan", headers=H, json={
        "opportunities": [
            {"id": "b", "title": "B", "score": 1, "evidence_count": 1},
            {"id": "a", "title": "A", "score": 2, "evidence_count": 2},
        ],
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["provenance"]["provider"] == "fake"
    assert [item["id"] for item in result["items"]] == ["a", "b"]
    assert result["items"][0]["milestone"] == "Validate the first opportunity"
    assert result["items"][0]["evidence_count"] == 2
    assert result["items"][0]["outcome_status"] == "not_measured"


def test_strategy_report_uses_model_copy_with_validated_citations(client, monkeypatch):
    monkeypatch.setattr("app.services.strategy.get_provider", lambda *_: FakeProvider({
        "executive_summary": "The provided workspace data contains customer feedback to review.",
        "customer_signal": ["The cited customer describes a great product."],
        "strategic_priorities": ["Review representative feedback before committing resources."],
        "risks": ["The supplied feedback may not represent every customer."],
        "recommended_next_steps": ["Compare the cited feedback with product telemetry."],
        "cited_ids": ["r1"],
    }))
    response = client.post("/v1/reports/strategy", headers=H, json={
        "records": [{"id": "r1", "text": "Great product", "rating": 5}],
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["provenance"]["provider"] == "fake"
    assert [citation["id"] for citation in result["citations"]] == ["r1"]
    assert result["customer_signal"] == ["The cited customer describes a great product."]


def test_multi_agent_runs_independent_agents_concurrently(client, monkeypatch):
    original = multi_agent._run_role
    active = 0
    maximum_active = 0

    async def delayed(role, *args, **kwargs):
        nonlocal active, maximum_active
        active += 1
        maximum_active = max(maximum_active, active)
        await asyncio.sleep(0.01)
        try:
            return await original(role, *args, **kwargs)
        finally:
            active -= 1

    monkeypatch.setattr("app.services.multi_agent._run_role", delayed)
    response = client.post("/v1/multi-agent/query/stream", headers=H, json={
        "question": "What should we improve?",
        "records": [{"id": "r1", "text": "The product is useful."}],
        "use_llm": False,
    })
    assert response.status_code == 200
    assert maximum_active == 2


def test_integration_client(client):
    transport = httpx.ASGITransport(app=app)
    c = AIServiceClient(base_url="http://test", api_key="test-key", transport=transport)
    out = asyncio.run(c.analyze(SAMPLE["records"][:20]))
    assert out["summary"]["analyzed"] == 20
    bad = AIServiceClient(base_url="http://test", api_key="wrong", transport=transport)
    with pytest.raises(AIServiceError):
        asyncio.run(bad.analyze(SAMPLE["records"][:2]))
