import asyncio
from types import SimpleNamespace

import pytest
from starlette.requests import Request
from starlette.responses import Response

from app import main
from app.schemas import PRDPayload, QualityEvaluationPayload, UserStoryPayload
from app.services.ai_client import AIServiceClient, request_id_context


class ArtifactCollection:
    def __init__(self):
        self.rows = []

    async def insert_one(self, item):
        self.rows.append(item)

    async def find_one(self, query, _projection=None):
        return next((
            item for item in self.rows
            if item.get("_id") == query.get("_id")
            and item.get("workspace_id") == query.get("workspace_id")
        ), None)

    async def update_one(self, query, update):
        item = await self.find_one(query)
        if not item:
            return SimpleNamespace(matched_count=0)
        version_condition = query.get("version")
        if isinstance(version_condition, dict) and version_condition.get("$exists") is False:
            if "version" in item:
                return SimpleNamespace(matched_count=0)
        elif version_condition is not None and item.get("version") != version_condition:
            return SimpleNamespace(matched_count=0)
        item.update(update.get("$set", {}))
        if "$push" in update:
            item.setdefault("versions", []).append(update["$push"]["versions"])
        return SimpleNamespace(matched_count=1)


class FakeDatabase:
    def __init__(self):
        self.artifacts = ArtifactCollection()

    def require(self):
        return SimpleNamespace(artifacts=self.artifacts)


def test_generated_prds_and_stories_use_and_store_workspace_sentiment(monkeypatch):
    database = FakeDatabase()
    calls = {}

    async def allow_workspace(*_args):
        return None

    async def workspace_records(_workspace_id):
        return [
            {"id": "feedback-1", "text": "Battery drains quickly", "source": "survey"},
            {"id": "feedback-2", "text": "Battery does not last", "source": "support"},
            {"id": "feedback-3", "text": "Dashboard is useful", "source": "survey"},
        ]

    async def workspace_analysis(_workspace_id, _records):
        return {
            "run": {"run_id": "analysis-123"},
            "summary": {
                "received": 3,
                "analyzed": 3,
                "counts": {"positive": 1, "neutral": 0, "negative": 2},
                "percentages": {"positive": 33.3, "neutral": 0, "negative": 66.7},
                "classification_policy": "Configured classifier",
            },
            "records": [
                {"id": "feedback-1", "label": "negative"},
                {"id": "feedback-2", "label": "negative"},
                {"id": "feedback-3", "label": "positive"},
            ],
            "themes": [
                {
                    "label": "Battery endurance",
                    "count": 2,
                    "negative_share": 1.0,
                    "avg_sentiment": -0.5,
                    "label_is_auto": True,
                    "record_ids": ["feedback-1", "feedback-2"],
                    "representative_ids": ["feedback-1"],
                },
                {
                    "label": "Dashboard",
                    "count": 1,
                    "negative_share": 0.0,
                    "avg_sentiment": 0.7,
                    "record_ids": ["feedback-3"],
                    "representative_ids": ["feedback-3"],
                },
            ],
        }

    async def ai_call(path, payload):
        calls[path] = payload
        if path == "/v1/prd":
            return {"prd": {"title": payload["title"]}, "provenance": {"provider": "template"}}
        return {"stories": [{"id": "story-1", "title": payload["title"]}], "provenance": {"provider": "template"}}

    monkeypatch.setattr(main, "database", database)
    monkeypatch.setattr(main, "_workspace", allow_workspace)
    monkeypatch.setattr(main, "_records", workspace_records)
    monkeypatch.setattr(main, "_run_analysis", workspace_analysis)
    monkeypatch.setattr(main, "_ai_call", ai_call)
    user = {"_id": "user-1"}

    prd_result = asyncio.run(main.generate_prd(
        "workspace-1", PRDPayload(title="Improve battery endurance"), user,
    ))
    story_result = asyncio.run(main.generate_user_stories(
        "workspace-1", UserStoryPayload(title="Improve battery endurance"), user,
    ))

    for path in ("/v1/prd", "/v1/user-stories"):
        assert calls[path]["workspace_context"]["analysis_id"] == "analysis-123"
        assert calls[path]["workspace_context"]["counts"]["negative"] == 2
        assert calls[path]["evidence"][0]["sentiment"] == "negative"
        assert {item["id"] for item in calls[path]["evidence"]} == {"feedback-1", "feedback-2"}
        assert calls[path]["workspace_context"]["evidence_selection"]["focus_theme"] == "Battery endurance"
    assert "Battery endurance" in calls["/v1/prd"]["opportunity_summary"]
    assert prd_result["workspace_context"]["focus_theme"]["label"] == "Battery endurance"
    assert story_result["workspace_context"]["analysis_id"] == "analysis-123"
    assert len(database.artifacts.rows) == 2
    assert all(row["content"]["workspace_context"]["analysis_id"] == "analysis-123" for row in database.artifacts.rows)
    assert all(row["version"] == 1 for row in database.artifacts.rows)
    assert all(row["versions"] == [] for row in database.artifacts.rows)
    assert all(result["artifact"]["id"] == str(row["_id"]) for result, row in zip(
        (prd_result, story_result), database.artifacts.rows,
    ))


def test_product_artifact_edits_are_versioned_and_preserve_evidence(monkeypatch):
    database = FakeDatabase()
    artifact_id = main.ObjectId()
    original_content = {
        "prd": {
            "title": "Original title",
            "problem": "Original problem",
            "proposed_solution": "Original solution",
            "goals": ["Original goal"],
            "requirements": [],
            "acceptance_criteria": [],
            "success_metrics": [],
            "risks": [],
            "open_questions": [],
            "evidence": [{"id": "feedback-1", "excerpt": "Keep this citation."}],
        },
        "workspace_context": {"analysis_id": "analysis-1"},
        "provenance": {"provider": "template"},
    }
    database.artifacts.rows.append({
        "_id": artifact_id, "workspace_id": "workspace-1", "type": "prd",
        "title": "Original title", "content": original_content, "version": 1,
        "versions": [], "created_at": main.datetime.now(main.timezone.utc),
    })

    async def allow_workspace(*_args):
        return None

    monkeypatch.setattr(main, "database", database)
    monkeypatch.setattr(main, "_workspace", allow_workspace)
    user = {"_id": "user-1", "role": "analyst"}
    updated = asyncio.run(main.update_product_artifact(
        "workspace-1",
        str(artifact_id),
        main.ArtifactUpdatePayload(
            title="Updated title",
            expected_version=1,
            content={"prd": {
                **original_content["prd"],
                "title": "Updated title",
                "problem": "Updated problem",
                "evidence": [{"id": "forged", "excerpt": "Do not replace evidence."}],
            }},
        ),
        user,
    ))

    stored = database.artifacts.rows[0]
    assert updated["version"] == 2
    assert stored["versions"][0]["version"] == 1
    assert stored["versions"][0]["content"] == original_content
    assert stored["content"]["prd"]["problem"] == "Updated problem"
    assert stored["content"]["prd"]["evidence"] == original_content["prd"]["evidence"]
    assert stored["content"]["workspace_context"] == original_content["workspace_context"]
    assert stored["content"]["provenance"] == original_content["provenance"]

    with pytest.raises(main.HTTPException) as stale_version:
        asyncio.run(main.update_product_artifact(
            "workspace-1",
            str(artifact_id),
            main.ArtifactUpdatePayload(
                title="Stale title", content=stored["content"], expected_version=1,
            ),
            user,
        ))
    assert stale_version.value.status_code == 409


def test_restore_artifact_version_saves_the_current_content_as_a_new_version(monkeypatch):
    database = FakeDatabase()
    artifact_id = main.ObjectId()
    original_content = {
        "prd": {
            "title": "PRD", "problem": "Version one", "proposed_solution": "Solution",
            "goals": [], "requirements": [], "acceptance_criteria": [], "success_metrics": [],
            "risks": [], "open_questions": [], "evidence": [],
        },
    }
    database.artifacts.rows.append({
        "_id": artifact_id, "workspace_id": "workspace-1", "type": "prd", "title": "PRD",
        "content": original_content, "version": 2, "versions": [{
            "version": 1, "title": "PRD", "content": original_content,
        }],
    })

    async def allow_workspace(*_args):
        return None

    monkeypatch.setattr(main, "database", database)
    monkeypatch.setattr(main, "_workspace", allow_workspace)
    restored = asyncio.run(main.restore_artifact_version(
        "workspace-1", str(artifact_id), 1,
        main.ArtifactRestorePayload(expected_version=2),
        {"_id": "user-1", "role": "analyst"},
    ))

    assert restored["version"] == 3
    assert database.artifacts.rows[0]["versions"][-1]["version"] == 2
    assert database.artifacts.rows[0]["content"] == original_content


def test_roadmap_execution_updates_are_versioned_and_keep_evidence(monkeypatch):
    database = FakeDatabase()
    artifact_id = main.ObjectId()
    original_item = {
        "id": "theme-1", "title": "Improve delivery", "horizon": "Now",
        "milestone": "Validate delivery options", "rationale": "Customer evidence",
        "evidence_count": 2, "score": 1.5, "evidence_ids": ["feedback-1", "feedback-2"],
        "dependencies": [], "input_sources": {"reach": "reviewed"}, "validation_status": "provisional",
        "owner": "", "status": "planned", "target_date": None, "success_metric": "",
        "baseline_metric": "", "actual_result": "", "outcome_status": "not_measured", "jira_url": "",
    }
    original_content = {
        "items": [original_item], "filters": {},
        "artifact": {"id": str(artifact_id), "type": "roadmap-plan", "title": "Product roadmap", "version": 1},
    }
    database.artifacts.rows.append({
        "_id": artifact_id, "workspace_id": "workspace-1", "type": "roadmap-plan",
        "title": "Product roadmap", "content": original_content, "version": 1, "versions": [],
    })

    async def allow_workspace(*_args):
        return None

    monkeypatch.setattr(main, "database", database)
    monkeypatch.setattr(main, "_workspace", allow_workspace)
    updated_item = {
        **original_item, "owner": "Alex", "status": "in_progress",
        "success_metric": "On-time delivery > 95%", "baseline_metric": "82% in Q1",
        "actual_result": "94% in Q2", "outcome_status": "achieved",
    }
    updated = asyncio.run(main.update_product_artifact(
        "workspace-1", str(artifact_id),
        main.ArtifactUpdatePayload(
            title="Product roadmap",
            content={"items": [updated_item], "filters": {}, "artifact": original_content["artifact"]},
            expected_version=1,
        ),
        {"_id": "user-1", "role": "analyst"},
    ))

    assert updated["version"] == 2
    assert updated["content"]["items"][0]["owner"] == "Alex"
    assert updated["content"]["items"][0]["evidence_ids"] == ["feedback-1", "feedback-2"]
    assert updated["content"]["items"][0]["baseline_metric"] == "82% in Q1"
    assert updated["content"]["items"][0]["actual_result"] == "94% in Q2"
    assert updated["content"]["items"][0]["outcome_status"] == "achieved"
    assert updated["content"]["artifact"]["version"] == 2


def test_quality_evaluation_reports_sample_metrics_and_invalid_evidence(monkeypatch):
    async def allow_workspace(*_args):
        return None

    async def workspace_records(_workspace_id):
        return [
            {"id": "feedback-1", "feedback_id": "db-1", "text": "Good billing", "source": "survey"},
            {"id": "feedback-2", "feedback_id": "db-2", "text": "Slow support", "source": "survey"},
        ]

    async def workspace_analysis(_workspace_id, _records):
        return {
            "records": [
                {"id": "feedback-1", "label": "positive", "theme": "Billing"},
                {"id": "feedback-2", "label": "negative", "theme": "Support"},
            ],
            "themes": [{"record_ids": ["feedback-1", "feedback-2"]}],
            "aspects": [{"aspect": "payment", "evidence_ids": ["feedback-1"]}],
            "insights": [{"evidence_ids": ["not-in-workspace"]}],
        }

    monkeypatch.setattr(main, "_workspace", allow_workspace)
    monkeypatch.setattr(main, "_records", workspace_records)
    monkeypatch.setattr(main, "_run_analysis", workspace_analysis)
    payload = QualityEvaluationPayload(records=[
        {"feedback_id": "feedback-1", "expected_sentiment": "positive", "expected_theme": "Billing", "expected_aspects": ["payment"]},
        {"feedback_id": "feedback-2", "expected_sentiment": "negative", "expected_theme": "Support", "expected_aspects": ["speed"]},
    ])

    result = asyncio.run(main.evaluate_workspace_quality(
        "workspace-1", payload, {"_id": "admin-1", "role": "admin"},
    ))

    assert result["evaluated_records"] == 2
    assert result["sentiment_accuracy"] == 1
    assert result["theme_agreement"] == 1
    assert result["aspect_f1"] == pytest.approx(0.6667)
    assert result["evidence_id_integrity"] == 0.75
    assert result["invalid_evidence_references"] == 1


def test_workspace_record_filters_include_boundaries_and_customer_segment():
    records = [
        {"id": "inside", "product_id": "earbuds", "source": "survey", "customer_segment": "new",
         "timestamp": "2026-04-10T12:00:00+00:00"},
        {"id": "old", "product_id": "earbuds", "source": "survey", "customer_segment": "new",
         "timestamp": "2026-04-09T23:59:00+00:00"},
        {"id": "other-segment", "product_id": "earbuds", "source": "survey", "customer_segment": "returning",
         "timestamp": "2026-04-10T12:00:00+00:00"},
    ]

    selected = main._filter_feedback_records(records, {
        "product_id": "earbuds", "source": "survey", "customer_segment": "new",
        "date_from": "2026-04-10", "date_to": "2026-04-10",
    })

    assert [record["id"] for record in selected] == ["inside"]


def test_workspace_data_deletion_is_audited_and_owner_restricted(monkeypatch):
    class DeletionCollection:
        def __init__(self):
            self.deleted = []
            self.inserted = []

        async def delete_many(self, query):
            self.deleted.append(query)
            return SimpleNamespace(deleted_count=1)

        async def find_one(self, _query):
            return None

        async def insert_one(self, item):
            self.inserted.append(item)

        async def update_one(self, _query, _update):
            return SimpleNamespace(matched_count=1)

    collection_names = (
        "feedback", "feedback_imports", "analysis_runs", "analysis_jobs",
        "agent_runs", "prioritization_runs", "artifacts",
    )
    collections = {name: DeletionCollection() for name in (*collection_names, "audit_logs", "workspaces")}
    database = SimpleNamespace(require=lambda: SimpleNamespace(**collections))
    workspace_id = str(main.ObjectId())

    async def owner_membership(*_args):
        return {"role": "owner"}

    monkeypatch.setattr(main, "database", database)
    monkeypatch.setattr(main, "_workspace", owner_membership)
    result = asyncio.run(main.delete_workspace_data(
        workspace_id, main.DeleteWorkspaceDataPayload(confirmation="DELETE ALL WORKSPACE DATA"),
        {"_id": "owner-1", "role": "user"},
    ))

    assert result["workspace_id"] == workspace_id
    assert result["deleted_counts"] == {name: 1 for name in collection_names}
    assert len(collections["audit_logs"].inserted) == 2
    assert collections["audit_logs"].inserted[-1]["action"] == "workspace.data_purged"

    async def analyst_membership(*_args):
        return {"role": "analyst"}

    monkeypatch.setattr(main, "_workspace", analyst_membership)
    with pytest.raises(main.HTTPException) as error:
        asyncio.run(main.delete_workspace_data(
            workspace_id, main.DeleteWorkspaceDataPayload(confirmation="DELETE ALL WORKSPACE DATA"),
            {"_id": "analyst-1", "role": "analyst"},
        ))
    assert error.value.status_code == 403


def test_user_story_edits_cannot_replace_evidence_citations(monkeypatch):
    database = FakeDatabase()
    artifact_id = main.ObjectId()
    content = {"stories": [{
        "id": "story-1", "title": "Original story", "story": "As a user...",
        "user_role": "user", "business_value": "Save time",
        "acceptance_criteria": ["Works"], "evidence_ids": ["feedback-1"], "priority": "medium",
    }]}
    database.artifacts.rows.append({
        "_id": artifact_id, "workspace_id": "workspace-1", "type": "user-stories",
        "title": "Stories", "content": content, "version": 1, "versions": [],
    })

    async def allow_workspace(*_args):
        return None

    monkeypatch.setattr(main, "database", database)
    monkeypatch.setattr(main, "_workspace", allow_workspace)
    updated = asyncio.run(main.update_product_artifact(
        "workspace-1", str(artifact_id),
        main.ArtifactUpdatePayload(
            title="Stories", expected_version=1,
            content={"stories": [{
                **content["stories"][0], "title": "Edited story", "evidence_ids": ["forged-id"],
            }]},
        ),
        {"_id": "user-1", "role": "analyst"},
    ))

    assert updated["content"]["stories"][0]["title"] == "Edited story"
    assert updated["content"]["stories"][0]["evidence_ids"] == ["feedback-1"]


def test_ai_service_headers_propagate_backend_request_id():
    token = request_id_context.set("request-123")
    try:
        assert AIServiceClient._headers("internal-key") == {
            "X-API-Key": "internal-key",
            "X-Request-ID": "request-123",
        }
        assert AIServiceClient._headers("") == {"X-Request-ID": "request-123"}
    finally:
        request_id_context.reset(token)


def test_request_middleware_returns_and_propagates_a_correlation_id():
    async def exercise_middleware():
        request = Request({
            "type": "http",
            "method": "GET",
            "path": "/health",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
            "http_version": "1.1",
        })

        async def call_next(_request):
            assert request_id_context.get()
            return Response("ok")

        return await main.request_diagnostics(request, call_next)

    response = asyncio.run(exercise_middleware())
    assert response.status_code == 200
    assert len(response.headers["X-Request-ID"]) == 32
