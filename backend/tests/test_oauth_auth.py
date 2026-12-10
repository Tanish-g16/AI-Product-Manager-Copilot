import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

from app import main


class OAuthCollection:
    def __init__(self, unique_fields=()):
        self.rows = []
        self.unique_fields = unique_fields

    async def find_one(self, query, _projection=None):
        return next(
            (row for row in self.rows if all(row.get(key) == value for key, value in query.items())),
            None,
        )

    async def insert_one(self, row):
        if any(
            all(existing.get(key) == row.get(key) for key in self.unique_fields)
            for existing in self.rows
        ):
            raise DuplicateKeyError("duplicate key")
        self.rows.append(row)

    async def update_one(self, query, update):
        row = await self.find_one(query)
        if row:
            row.update(update.get("$set", {}))


class OAuthDatabase:
    def __init__(self):
        self.users = OAuthCollection(("_id",))
        self.oauth_identities = OAuthCollection(("provider", "subject"))
        self.workspaces = OAuthCollection(("_id",))
        self.workspace_members = OAuthCollection(("workspace_id", "user_id"))

    def require(self):
        return SimpleNamespace(
            users=self.users,
            oauth_identities=self.oauth_identities,
            workspaces=self.workspaces,
            workspace_members=self.workspace_members,
        )


def test_google_oauth_registration_creates_account_workspace_and_identity(monkeypatch):
    db = OAuthDatabase()
    monkeypatch.setattr(main, "database", db)

    user, created = asyncio.run(main._oauth_account(
        provider="google",
        subject="google-subject",
        email="person@example.com",
        name="Product User",
        email_verified=True,
        role="user",
        flow="register",
    ))

    assert created is True
    assert user["email_verified"] is True
    assert len(db.workspaces.rows) == 1
    assert db.workspace_members.rows[0]["user_id"] == user["_id"]
    identity = db.oauth_identities.rows[0]
    assert identity["provider"] == "google"
    assert identity["subject"] == "google-subject"
    assert identity["user_id"] == user["_id"]

    signed_in_user, created_again = asyncio.run(main._oauth_account(
        provider="google",
        subject="google-subject",
        email="person@example.com",
        name="Product User",
        email_verified=True,
        role="user",
        flow="signin",
    ))

    assert created_again is False
    assert signed_in_user["_id"] == user["_id"]
    assert len(db.workspaces.rows) == 1


def test_unverified_microsoft_email_cannot_link_an_existing_account(monkeypatch):
    db = OAuthDatabase()
    db.users.rows.append({
        "_id": "person@example.com",
        "email": "person@example.com",
        "name": "Existing account",
        "role": "user",
        "status": "active",
        "email_verified": True,
    })
    monkeypatch.setattr(main, "database", db)

    with pytest.raises(HTTPException) as error:
        asyncio.run(main._oauth_account(
            provider="microsoft",
            subject="microsoft-subject",
            email="person@example.com",
            name="Other User",
            email_verified=False,
            role="user",
            flow="signin",
        ))

    assert error.value.status_code == 409
    assert error.value.detail == "account_conflict"
    assert not db.oauth_identities.rows


def test_microsoft_registration_uses_provider_identity_without_password(monkeypatch):
    db = OAuthDatabase()
    monkeypatch.setattr(main, "database", db)

    user, created = asyncio.run(main._oauth_account(
        provider="microsoft",
        subject="microsoft-subject",
        email="person@example.com",
        name="Product User",
        email_verified=False,
        role="user",
        flow="register",
    ))

    assert created is True
    assert user["email_verified"] is False
    assert "password_hash" not in user
    assert db.oauth_identities.rows[0]["subject"] == "microsoft-subject"


def test_oauth_start_explains_when_google_credentials_are_missing(monkeypatch):
    monkeypatch.setattr(main, "get_settings", lambda: SimpleNamespace(
        frontend_url="http://localhost:5173",
        google_client_id="",
        google_client_secret="",
    ))

    response = TestClient(main.app).get(
        "/api/auth/oauth/google?flow=register&role=user",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "http://localhost:5173/#oauth_error=provider_not_configured"


def test_microsoft_issuer_is_bound_to_tenant_id():
    tenant_id = "9188040d-6c67-4c5b-b112-36a304b66dad"
    claims = {
        "tid": tenant_id,
        "iss": f"https://login.microsoftonline.com/{tenant_id}/v2.0",
    }

    assert main._valid_microsoft_issuer(claims, "common")
    assert not main._valid_microsoft_issuer(claims, "00000000-0000-0000-0000-000000000000")
