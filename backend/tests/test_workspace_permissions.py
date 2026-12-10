import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import main


class AsyncCursor:
    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class RegistrationCollection:
    def __init__(self):
        self.rows = []

    async def find_one(self, query, _projection=None):
        return next((row for row in self.rows if all(row.get(key) == value for key, value in query.items())), None)

    async def insert_one(self, row):
        self.rows.append(row)

    def find(self, _query, _projection=None):
        return AsyncCursor()


class MembershipCollection(RegistrationCollection):
    async def find_one(self, _query):
        return self.rows[0] if self.rows else None


class RegistrationDatabase:
    def __init__(self):
        self.users = RegistrationCollection()
        self.workspaces = RegistrationCollection()
        self.workspace_members = MembershipCollection()

    def require(self):
        return SimpleNamespace(
            users=self.users,
            workspaces=self.workspaces,
            workspace_members=self.workspace_members,
        )


def test_analyst_registration_grants_permissions_for_exposed_workflows(monkeypatch):
    db = RegistrationDatabase()
    monkeypatch.setattr(main, "database", db)

    asyncio.run(main.register(main.AuthPayload(
        name="Product Manager",
        email="manager@example.com",
        password="not-a-real-password",
        role="analyst",
    )))

    membership = db.workspace_members.rows[0]
    assert {"stories.generate", "jira.create"} <= set(membership["permissions"])
    user = {"_id": "manager@example.com", "role": "analyst"}
    for permission in ("stories.generate", "jira.create"):
        asyncio.run(main._workspace(membership["workspace_id"], user, permission))

    with pytest.raises(HTTPException) as error:
        asyncio.run(main._workspace(membership["workspace_id"], user, "admin.manage"))
    assert error.value.status_code == 403
