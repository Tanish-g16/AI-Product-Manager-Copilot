import asyncio
from copy import deepcopy
from types import SimpleNamespace

from pymongo import ReturnDocument

from app import main


class AsyncCursor:
    def __init__(self, rows):
        self.rows = rows

    def sort(self, key, direction):
        self.rows.sort(key=lambda row: row.get(key), reverse=direction < 0)
        return self

    def limit(self, count):
        self.rows = self.rows[:count]
        return self

    async def __aiter__(self):
        for row in self.rows:
            yield row


class JobCollection:
    def __init__(self, job=None):
        self.job = deepcopy(job)

    async def insert_one(self, job):
        self.job = deepcopy(job)

    async def find_one_and_update(self, query, update, projection=None, return_document=None):
        if not self.job or self.job.get("_id") != query.get("_id"):
            return None
        if self.job.get("lease_token") != query.get("lease_token"):
            return None
        self.job["event_seq"] = self.job.get("event_seq", 0) + update["$inc"]["event_seq"]
        self.job.update(update["$set"])
        assert return_document == ReturnDocument.AFTER
        return {"event_seq": self.job["event_seq"]}

    async def update_one(self, query, update):
        if not self.job or self.job.get("_id") != query.get("_id"):
            return SimpleNamespace(matched_count=0)
        if "lease_token" in query and self.job.get("lease_token") != query["lease_token"]:
            return SimpleNamespace(matched_count=0)
        self.job.update(deepcopy(update.get("$set", {})))
        for key in update.get("$unset", {}):
            self.job.pop(key, None)
        return SimpleNamespace(matched_count=1)

    async def find_one(self, query, _projection=None):
        if not self.job or self.job.get("_id") != query.get("_id"):
            return None
        if "workspace_id" in query and self.job.get("workspace_id") != query["workspace_id"]:
            return None
        return deepcopy(self.job)


class EventCollection:
    def __init__(self):
        self.rows = []

    async def insert_one(self, event):
        self.rows.append(deepcopy(event))

    def find(self, query):
        return AsyncCursor([
            deepcopy(row) for row in self.rows
            if row["job_id"] == query["job_id"] and row["seq"] > query["seq"]["$gt"]
        ])


class AgentRunCollection:
    def __init__(self):
        self.rows = []

    async def insert_one(self, run):
        self.rows.append(deepcopy(run))


class FakeDatabase:
    def __init__(self, job=None):
        self.analysis_jobs = JobCollection(job)
        self.analysis_job_events = EventCollection()
        self.agent_runs = AgentRunCollection()
        self.workspaces = SimpleNamespace(find_one=self.find_workspace)

    async def find_workspace(self, query, _projection=None):
        return {"_id": query.get("_id")}

    def require(self):
        return self


def test_enqueue_analysis_job_persists_retryable_request(monkeypatch):
    database = FakeDatabase()
    monkeypatch.setattr(main, "database", database)
    user = {"_id": "user-1", "role": "analyst"}
    request = {"question": "What should we improve?", "use_llm": True}
    workspace_id = str(main.ObjectId())

    job_id = asyncio.run(main._enqueue_analysis_job(workspace_id, user, "question", request))

    assert database.analysis_jobs.job["_id"] == job_id
    assert database.analysis_jobs.job["workspace_id"] == workspace_id
    assert database.analysis_jobs.job["user_id"] == "user-1"
    assert database.analysis_jobs.job["request"] == request
    assert database.analysis_jobs.job["status"] == "queued"


def test_append_and_replay_analysis_job_events_in_sequence(monkeypatch):
    database = FakeDatabase({
        "_id": "job-1", "workspace_id": "workspace-1", "lease_token": "lease-1",
        "status": "processing", "event_seq": 0, "result": {"answer": "done"},
    })
    monkeypatch.setattr(main, "database", database)

    async def read_stream():
        await main._append_analysis_job_event("job-1", "lease-1", "agent_status", {"role": "customer"})
        await main._append_analysis_job_event("job-1", "lease-1", "completed", {"run_id": "run-1"})
        request = SimpleNamespace(is_disconnected=lambda: asyncio.sleep(0, result=False))
        return [event async for event in main._analysis_job_event_stream("workspace-1", "job-1", request)]

    events = asyncio.run(read_stream())

    assert database.analysis_job_events.rows[0]["seq"] == 1
    assert database.analysis_job_events.rows[1]["seq"] == 2
    assert "id: 1\nevent: agent_status" in events[0]
    assert "id: 2\nevent: completed" in events[1]
    assert '"answer": "done"' in events[1]


def test_analysis_job_worker_persists_result_and_terminal_events(monkeypatch):
    database = FakeDatabase({
        "_id": "job-1", "workspace_id": "workspace-1", "user_id": "user-1",
        "user_role": "analyst", "scope": "question",
        "request": {"question": "What should improve?", "response_language": "hi"},
        "request_id": "request-1", "lease_token": "lease-1", "status": "processing", "event_seq": 0,
    })
    monkeypatch.setattr(main, "database", database)

    async def allow_workspace(*_args):
        return None

    async def get_records(*_args):
        return [{"id": "feedback-1", "text": "The export is difficult.", "source": "import.csv"}]

    async def get_analysis(*_args):
        return {"run": {"run_id": "analysis-1"}, "summary": {"analyzed": 1}}

    class FakeAIServiceClient:
        async def stream(self, path, payload):
            assert path == "/v1/multi-agent/query/stream"
            assert payload["question"] == "What should improve?"
            assert payload["response_language"] == "hi"
            yield {"event": "agent_status", "data": {"role": "customer"}}
            yield {"event": "completed", "data": {
                "answer": "Improve exports.", "agents": [{"status": "complete"}],
            }}

    monkeypatch.setattr(main, "_workspace", allow_workspace)
    monkeypatch.setattr(main, "_records", get_records)
    monkeypatch.setattr(main, "_run_analysis", get_analysis)
    monkeypatch.setattr(main, "AIServiceClient", FakeAIServiceClient)

    asyncio.run(main._process_analysis_job(database.analysis_jobs.job, "lease-1"))

    assert database.analysis_jobs.job["status"] == "completed"
    assert database.analysis_jobs.job["run_id"] == database.agent_runs.rows[0]["run_id"]
    assert [event["event"] for event in database.analysis_job_events.rows] == [
        "lifecycle", "agent_status", "lifecycle", "completed",
    ]
    assert database.agent_runs.rows[0]["result"]["answer"] == "Improve exports."
    assert "request" not in database.analysis_jobs.job
    assert "lease_token" not in database.analysis_jobs.job
