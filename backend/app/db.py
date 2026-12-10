from contextlib import asynccontextmanager
from datetime import timezone
from typing import AsyncIterator

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo.errors import ServerSelectionTimeoutError
import certifi

from .config import Settings


class Database:
    def __init__(self) -> None:
        self.client: AsyncIOMotorClient | None = None
        self.db: AsyncIOMotorDatabase | None = None
        self.last_error: str | None = None

    async def connect(self, settings: Settings) -> None:
        if not settings.mongodb_uri:
            raise RuntimeError("MONGODB_URI is required")
        self.last_error = None
        self.client = AsyncIOMotorClient(
            settings.mongodb_uri,
            serverSelectionTimeoutMS=8000,
            connectTimeoutMS=8000,
            tz_aware=True,
            tzinfo=timezone.utc,
            tlsCAFile=settings.mongodb_tls_ca_file or certifi.where(),
        )
        try:
            await self.client.admin.command("ping")
        except ServerSelectionTimeoutError as exc:
            self.client.close()
            self.client = None
            self.last_error = (
                "MongoDB Atlas TLS/server selection failed. Check Atlas Network Access, "
                "cluster state, and URI credentials."
            )
            raise RuntimeError(
                "MongoDB Atlas connection failed during TLS/server selection. "
                "Add this machine's current public IP to Atlas Network Access, "
                "confirm the cluster is running, and verify the URI credentials. "
                f"Driver detail: {str(exc).split(':')[0]}"
            ) from exc
        self.db = self.client[settings.mongodb_database]
        await self.db.users.create_index("email", unique=True)
        await self.db.workspace_members.create_index([("workspace_id", 1), ("user_id", 1)], unique=True)
        await self.db.feedback.create_index([("workspace_id", 1), ("dedupe_key", 1)], unique=True)
        await self.db.feedback_predictions.create_index([("workspace_id", 1), ("feedback_id", 1)], unique=True)
        await self.db.audit_logs.create_index([("target_id", 1), ("created_at", -1)])
        await self.db.analysis_runs.create_index([("workspace_id", 1), ("created_at", -1)])
        await self.db.agent_runs.create_index([("workspace_id", 1), ("created_at", -1)])
        await self.db.analysis_jobs.create_index([("status", 1), ("lease_until", 1), ("created_at", 1)])
        await self.db.analysis_jobs.create_index([("workspace_id", 1), ("created_at", -1)])
        await self.db.analysis_jobs.create_index("expires_at", expireAfterSeconds=0)
        await self.db.analysis_job_events.create_index([("job_id", 1), ("seq", 1)], unique=True)
        await self.db.analysis_job_events.create_index("expires_at", expireAfterSeconds=0)
        await self.db.artifacts.create_index([("workspace_id", 1), ("type", 1), ("created_at", -1)])
        await self.db.prioritization_runs.create_index([("workspace_id", 1), ("created_at", -1)])
        await self.db.feedback_imports.create_index([("workspace_id", 1), ("created_at", -1)])
        await self.db.password_resets.create_index("expires_at", expireAfterSeconds=0)
        await self.db.login_challenges.create_index("expires_at", expireAfterSeconds=0)
        await self.db.oauth_states.create_index("expires_at", expireAfterSeconds=0)
        await self.db.oauth_codes.create_index("expires_at", expireAfterSeconds=0)
        await self.db.oauth_identities.create_index([("provider", 1), ("subject", 1)], unique=True)

    async def close(self) -> None:
        if self.client:
            self.client.close()
        self.client = None
        self.db = None

    def require(self) -> AsyncIOMotorDatabase:
        if self.db is None:
            detail = self.last_error or "Database is not connected"
            raise RuntimeError(detail)
        return self.db


database = Database()
