import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pymongo.errors import PyMongoError

from app import main


class AsyncCursor:
    def __init__(self, rows):
        self.rows = rows

    def sort(self, *_args):
        return self

    def limit(self, *_args):
        return self

    async def __aiter__(self):
        for row in self.rows:
            yield row


class PredictionCollection:
    def __init__(self):
        self.rows = []

    async def bulk_write(self, operations, ordered):
        assert ordered is False
        for operation in operations:
            query = operation._filter
            values = operation._doc["$set"]
            existing = next(
                (row for row in self.rows if row["workspace_id"] == query["workspace_id"]
                 and row["feedback_id"] == query["feedback_id"]),
                None,
            )
            if existing is None:
                self.rows.append(dict(values))
            else:
                existing.update(values)

    def find(self, query, _projection=None):
        feedback_ids = set(query["feedback_id"]["$in"])
        return AsyncCursor([
            {"label": row["label"]}
            for row in self.rows
            if row["workspace_id"] == query["workspace_id"] and row["feedback_id"] in feedback_ids
        ])


class AgentRunCollection:
    def __init__(self, error=None, rows=None):
        self.rows = rows or []
        self.error = error

    async def insert_one(self, row):
        if self.error:
            raise self.error
        self.rows.append(row)

    def find(self, query, projection=None):
        self.query = query
        self.projection = projection
        return AsyncCursor([
            row for row in self.rows
            if row["workspace_id"] == query["workspace_id"]
            and (
                "scope" not in query
                or query["scope"] == row.get("scope")
                or isinstance(query["scope"], dict)
                and row.get("scope", "question") != query["scope"].get("$ne")
            )
        ])


class FeedbackCollection:
    def __init__(self, rows):
        self.rows = rows
        self.query = None

    def find(self, query):
        self.query = query
        return AsyncCursor([row for row in self.rows if row["workspace_id"] == query["workspace_id"]])


class ImportCollection:
    async def find_one(self, _query):
        return {
            "rows": [{
                "id": "feedback-1",
                "workspace_id": "workspace-1",
                "text": "Great dashboard.",
                "source": "import.csv",
                "product_id": "/case/earbuds",
            }],
        }

    async def update_one(self, *_args, **_kwargs):
        return None


class FailingFeedbackInsert:
    async def insert_one(self, _item):
        raise PyMongoError("write failed for mongodb://user:secret@db.example/test")


class FakeDatabase:
    def __init__(self, **collections):
        self.collections = SimpleNamespace(**collections)

    def require(self):
        return self.collections


def test_predictions_persist_to_workspace_feedback_ids_and_aggregate(monkeypatch):
    collection = PredictionCollection()
    monkeypatch.setattr(main, "database", FakeDatabase(feedback_predictions=collection))
    records = [
        {"id": "public-feedback-1", "feedback_id": "mongo-feedback-1", "text": "Great dashboard."},
    ]
    analysis = {
        "run": {"run_id": "analysis-1"},
        "records": [
            {"id": "public-feedback-1", "label": "positive", "score": 0.9},
            {"id": "not-in-workspace", "label": "negative", "score": 0.8},
        ],
        "summary": {"received": 1},
    }

    summary = asyncio.run(main._persist_predictions("workspace-1", records, analysis))

    assert len(collection.rows) == 1
    assert collection.rows[0]["workspace_id"] == "workspace-1"
    assert collection.rows[0]["feedback_id"] == "mongo-feedback-1"
    assert collection.rows[0]["record_id"] == "public-feedback-1"
    assert collection.rows[0]["analysis_id"] == "analysis-1"
    assert summary["analyzed"] == 1
    assert summary["counts"] == {"positive": 1, "neutral": 0, "negative": 0}
    assert summary["received"] == 1


def test_workspace_records_keep_public_and_database_feedback_ids(monkeypatch):
    collection = FeedbackCollection([
        {
            "_id": "mongo-feedback-1",
            "id": "public-feedback-1",
            "workspace_id": "workspace-1",
            "text": "Great dashboard.",
            "source": "import.csv",
            "product_id": "/case/earbuds",
        },
        {
            "_id": "mongo-feedback-2",
            "id": "other-workspace-record",
            "workspace_id": "workspace-2",
            "text": "Not this workspace.",
            "source": "import.csv",
        },
    ])
    monkeypatch.setattr(main, "database", FakeDatabase(feedback=collection))

    records = asyncio.run(main._records("workspace-1"))

    assert collection.query == {"workspace_id": "workspace-1"}
    assert records == [{
        "id": "public-feedback-1",
        "feedback_id": "mongo-feedback-1",
        "text": "Great dashboard.",
        "source": "import.csv",
        "timestamp": None,
        "modified_at": None,
        "rating": None,
        "product_id": "/case/earbuds",
        "customer_segment": None,
    }]


def test_feedback_import_persistence_error_is_returned_without_credentials(monkeypatch):
    async def allow_workspace(*_args):
        return None

    monkeypatch.setattr(main, "_workspace", allow_workspace)
    monkeypatch.setattr(
        main,
        "database",
        FakeDatabase(feedback_imports=ImportCollection(), feedback=FailingFeedbackInsert()),
    )
    payload = main.ImportConfirmPayload(import_id="a" * 32)

    with pytest.raises(HTTPException) as error:
        asyncio.run(main.confirm_feedback_import(
            "workspace-1", payload, {"_id": "user-1"},
        ))

    assert error.value.status_code == 503
    assert "write failed" in error.value.detail
    assert "secret" not in error.value.detail


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["complete", "complete"], "COMPLETED"),
        (["complete", "failed"], "PARTIAL_COMPLETION"),
        (["failed", "failed"], "FAILED"),
    ],
)
def test_agent_run_lifecycle_is_set_only_after_successful_persistence(monkeypatch, statuses, expected):
    collection = AgentRunCollection()
    monkeypatch.setattr(main, "database", FakeDatabase(agent_runs=collection))
    result = {
        "analysis_id": "analysis-1",
        "answer": "Structured synthesis",
        "lifecycle_status": "SYNTHESIZING",
        "agents": [{"status": status} for status in statuses],
    }

    lifecycle = asyncio.run(main._persist_agent_run("workspace-1", "question", result))

    assert lifecycle == expected
    assert result["lifecycle_status"] == expected
    assert result["persisted_at"]
    assert collection.rows[0]["workspace_id"] == "workspace-1"
    assert collection.rows[0]["status"] == expected
    assert collection.rows[0]["scope"] == "question"


def test_agent_run_persistence_failure_is_reported_as_incomplete(monkeypatch):
    collection = AgentRunCollection(PyMongoError("database unavailable"))
    monkeypatch.setattr(main, "database", FakeDatabase(agent_runs=collection))
    result = {"agents": [{"status": "complete"}]}

    with pytest.raises(HTTPException) as error:
        asyncio.run(main._persist_agent_run("workspace-1", "question", result))

    assert error.value.status_code == 503
    assert "synthesis is not complete" in error.value.detail
    assert not collection.rows


def test_agent_run_history_is_limited_to_the_requested_workspace(monkeypatch):
    collection = AgentRunCollection(rows=[
        {
            "_id": "run-1", "workspace_id": "workspace-1", "question": "First question",
            "status": "COMPLETED", "created_at": "2026-01-01T00:00:00Z", "result": {"answer": "First"},
        },
        {
            "_id": "run-2", "workspace_id": "workspace-2", "question": "Other workspace",
            "status": "COMPLETED", "created_at": "2026-01-02T00:00:00Z", "result": {"answer": "Other"},
        },
    ])

    async def allow_workspace(*_args):
        return None

    monkeypatch.setattr(main, "_workspace", allow_workspace)
    monkeypatch.setattr(main, "database", FakeDatabase(agent_runs=collection))

    result = asyncio.run(main.list_agent_runs("workspace-1", 20, {"_id": "user-1"}))

    assert [item["id"] for item in result] == ["run-1"]
    assert result[0]["question"] == "First question"
    assert result[0]["result"] == {"answer": "First"}
    assert collection.query == {"workspace_id": "workspace-1", "scope": {"$ne": "workspace"}}
    assert collection.projection == {
        "question": 1, "scope": 1, "trigger_question": 1,
        "status": 1, "created_at": 1, "result": 1,
    }


def test_workspace_agent_history_is_scoped_and_separate_from_question_runs(monkeypatch):
    collection = AgentRunCollection(rows=[
        {
            "_id": "question-run", "workspace_id": "workspace-1", "scope": "question",
            "question": "What do customers need?", "status": "COMPLETED", "result": {},
        },
        {
            "_id": "workspace-run", "workspace_id": "workspace-1", "scope": "workspace",
            "question": "Workspace-wide agent analysis", "trigger_question": "What do customers need?",
            "status": "COMPLETED", "result": {"agents": []},
        },
        {
            "_id": "other-workspace-run", "workspace_id": "workspace-2", "scope": "workspace",
            "question": "Workspace-wide agent analysis", "status": "COMPLETED", "result": {},
        },
    ])

    async def allow_workspace(*_args):
        return None

    monkeypatch.setattr(main, "_workspace", allow_workspace)
    monkeypatch.setattr(main, "database", FakeDatabase(agent_runs=collection))

    result = asyncio.run(main.list_workspace_agent_runs("workspace-1", 5, {"_id": "user-1"}))

    assert [item["id"] for item in result] == ["workspace-run"]
    assert result[0]["scope"] == "workspace"
    assert result[0]["trigger_question"] == "What do customers need?"
    assert collection.query == {"workspace_id": "workspace-1", "scope": "workspace"}


def test_workspace_agent_run_persists_scope_and_trigger_question(monkeypatch):
    collection = AgentRunCollection()
    monkeypatch.setattr(main, "database", FakeDatabase(agent_runs=collection))
    result = {"agents": [{"status": "complete"}]}

    asyncio.run(main._persist_agent_run(
        "workspace-1",
        "Workspace-wide agent analysis",
        result,
        scope="workspace",
        trigger_question="What do customers need?",
    ))

    assert result["scope"] == "workspace"
    assert result["trigger_question"] == "What do customers need?"
    assert collection.rows[0]["scope"] == "workspace"
    assert collection.rows[0]["trigger_question"] == "What do customers need?"


def test_workspace_agent_stream_enqueues_a_workspace_scoped_job(monkeypatch):
    captured = {}

    async def allow_workspace(*_args):
        return None

    async def enqueue(workspace_id, user, scope, request_payload):
        captured.update(workspace_id=workspace_id, user=user, scope=scope, request=request_payload)
        return "job-1"

    async def stream(*_args, **_kwargs):
        yield b"event: job\ndata: {\"job_id\":\"job-1\"}\n\n"

    monkeypatch.setattr(main, "_workspace", allow_workspace)
    monkeypatch.setattr(main, "_enqueue_analysis_job", enqueue)
    monkeypatch.setattr(main, "_analysis_job_event_stream", stream)
    payload = main.WorkspaceAgentPayload(trigger_question="What should we improve?", response_language="ta")

    response = asyncio.run(main.workspace_multi_agent_query_stream(
        "workspace-1", payload, object(), {"_id": "user-1", "role": "analyst"},
    ))

    async def read_stream():
        return b"".join([chunk async for chunk in response.body_iterator])

    body = asyncio.run(read_stream())

    assert captured["workspace_id"] == "workspace-1"
    assert captured["scope"] == "workspace"
    assert captured["request"]["trigger_question"] == "What should we improve?"
    assert captured["request"]["response_language"] == "ta"
    assert b"event: job" in body
