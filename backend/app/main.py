from contextlib import asynccontextmanager, suppress
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import html
import httpx
import io
import json
import asyncio
import logging
import re
import smtplib
import secrets
from time import perf_counter
from email.message import EmailMessage
from typing import Any, Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from authlib.integrations.base_client.errors import OAuthError
from authlib.integrations.starlette_client import OAuth
from bson import ObjectId
from joserfc.errors import JoseError
from pymongo import ReturnDocument, UpdateOne
from pymongo.errors import DuplicateKeyError, PyMongoError
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import EmailStr, TypeAdapter, ValidationError
from starlette.middleware.sessions import SessionMiddleware

from .config import get_settings
from .db import database
from .schemas import (AuthPayload, CopilotPayload, ForgotPasswordPayload, JiraIssuePayload, LoginPayload,
                      MultiAgentPayload, PRDPayload, ResetPasswordPayload, ResendLoginPayload,
                      RoadmapPayload, StrategyReportPayload, UserStoryPayload, AnalystCreatePayload,
                      AnalystPermissionsPayload, AnalystStatusPayload, AnalystWorkspacesPayload,
                      ImportConfirmPayload, WorkspaceAgentPayload, WorkspaceFiltersPayload,
                      VerifyLoginPayload, WorkspacePayload, ArtifactRestorePayload,
                      ArtifactUpdatePayload, DeleteWorkspaceDataPayload,
                      QualityEvaluationPayload, OAuthCodePayload)
from .security import create_token, current_user, hash_password, require_admin, verify_password
from .services.ai_client import AIServiceClient, AIServiceError, request_id_context

log = logging.getLogger("prodexa.backend")
email_validator = TypeAdapter(EmailStr)

ROLE_FEEDBACK_LIMITS = {"user": 10, "analyst": 1000, "admin": 1000}
ANALYST_WORKSPACE_PERMISSIONS = (
    "feedback.read", "feedback.write", "ai.use", "prioritization.use",
    "prd.generate", "stories.generate", "reports.export", "jira.create",
)


def _storage_error_detail(action: str, error: Exception) -> str:
    detail = str(error).strip() or "No additional driver detail was provided."
    detail = re.sub(r"(?i)(mongodb(?:\+srv)?://)[^@\s/]+@", r"\1[redacted]@", detail)
    return f"{action} failed ({type(error).__name__}): {detail}"


def _feedback_limit(user: dict[str, Any]) -> int:
    return ROLE_FEEDBACK_LIMITS.get(user.get("role", "user"), 10)


def _public_workspace(item: dict[str, Any]) -> dict[str, Any]:
    return {"id": str(item["_id"]), "name": item["name"], "description": item.get("description", "")}


def _record(item: dict[str, Any]) -> dict[str, Any]:
    timestamp = item.get("timestamp")
    if isinstance(timestamp, datetime):
        timestamp = timestamp.isoformat()
    modified_at = item.get("updated_at") or item.get("imported_at")
    if isinstance(modified_at, datetime):
        modified_at = modified_at.isoformat()
    return {"id": item.get("id"), "feedback_id": str(item["_id"]), "text": item.get("text"), "source": item.get("source"),
            "timestamp": timestamp, "modified_at": modified_at, "rating": item.get("rating"),
            "product_id": item.get("product_id"), "customer_segment": item.get("customer_segment")}


async def _workspace(workspace_id: str, user: dict[str, Any], permission: str | None = None) -> dict[str, Any]:
    if not ObjectId.is_valid(workspace_id):
        raise HTTPException(404, "Workspace not found")
    workspace = await database.require().workspaces.find_one({"_id": ObjectId(workspace_id)}, {"data_purge_lock": 1})
    if not workspace:
        raise HTTPException(404, "Workspace not found")
    if workspace.get("data_purge_lock"):
        raise HTTPException(409, "Workspace data deletion is in progress")
    if user.get("role") == "admin":
        return {"workspace_id": workspace_id, "user_id": user["_id"], "role": "admin", "permissions": ["*"]}
    membership = await database.require().workspace_members.find_one({"workspace_id": workspace_id, "user_id": user["_id"]})
    if not membership:
        raise HTTPException(404, "Workspace not found")
    if permission and membership.get("role") not in {"owner", "admin"}:
        permissions = set(membership.get("permissions", [])) | set(user.get("permissions", []))
        if "*" not in permissions and permission not in permissions:
            raise HTTPException(403, f"Permission required: {permission}")
    return membership


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    if settings.env == "production" and not settings.jwt_secret:
        raise RuntimeError("JWT_SECRET is required in production")
    if settings.env == "production" and not settings.ai_service_api_key:
        raise RuntimeError("AI_SERVICE_API_KEY is required in production")
    if settings.mongodb_uri:
        try:
            await database.connect(settings)
        except RuntimeError:
            if settings.env == "production":
                raise
            log.exception("MongoDB unavailable; development server is running in degraded mode")
    worker_task = None
    if getattr(database, "db", None) is not None:
        worker_task = asyncio.create_task(_analysis_job_worker(), name="analysis-job-worker")
    try:
        yield
    finally:
        if worker_task:
            worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await worker_task
        await database.close()


app = FastAPI(title="Prodexa API", version="1.0.0", lifespan=lifespan)
settings = get_settings()
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.oauth_session_secret or settings.jwt_secret or secrets.token_urlsafe(32),
    session_cookie="nexora_oauth_session",
    max_age=600,
    same_site="lax",
    https_only=settings.env == "production",
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

oauth = OAuth()
oauth.register(
    name="google",
    client_id=settings.google_client_id,
    client_secret=settings.google_client_secret,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
)
oauth.register(
    name="microsoft",
    client_id=settings.microsoft_client_id,
    client_secret=settings.microsoft_client_secret,
    server_metadata_url=(
        f"https://login.microsoftonline.com/{settings.microsoft_tenant_id}"
        "/v2.0/.well-known/openid-configuration"
    ),
    client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
)

@app.middleware("http")
async def request_diagnostics(request: Request, call_next):
    request_id = uuid4().hex
    context_token = request_id_context.set(request_id)
    started_at = perf_counter()
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        log.info(
            "request completed request_id=%s method=%s path=%s status=%s duration_ms=%d",
            request_id, request.method, request.url.path, response.status_code,
            round((perf_counter() - started_at) * 1000),
        )
        return response
    except Exception:
        log.exception(
            "request failed request_id=%s method=%s path=%s",
            request_id, request.method, request.url.path,
        )
        raise
    finally:
        request_id_context.reset(context_token)


@app.get("/health")
async def health():
    if database.db is None:
        return {"status": "degraded", "database": "unavailable", "detail": database.last_error}
    await database.db.command("ping")
    return {"status": "ok", "database": "ok"}


@app.post("/api/auth/register")
async def register(payload: AuthPayload):
    db = database.require()
    email = payload.email.lower()
    if await db.users.find_one({"_id": email}):
        raise HTTPException(409, "An account with this email already exists")
    user_id = email
    account_status = "pending_approval" if payload.role == "analyst" else "active"
    await db.users.insert_one({"_id": user_id, "email": email, "name": payload.name.strip(),
                               "password_hash": hash_password(payload.password), "role": payload.role, "status": account_status,
                               "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc)})
    workspace_id = ObjectId()
    await db.workspaces.insert_one({"_id": workspace_id, "name": f"{payload.name}'s workspace", "description": "",
                                    "owner_id": user_id, "created_at": datetime.now(timezone.utc)})
    membership = {"workspace_id": str(workspace_id), "user_id": user_id,
                  "role": "analyst" if payload.role == "analyst" else "owner"}
    if payload.role == "analyst":
        membership["permissions"] = list(ANALYST_WORKSPACE_PERMISSIONS)
    await db.workspace_members.insert_one(membership)
    notification_sent = None
    notification_detail = None
    message = "Account created successfully. Please sign in to continue."
    if payload.role == "analyst":
        message = "Product manager access request submitted for administrator approval."
        admin_emails = [row["email"] async for row in db.users.find(
            {"role": "admin", "$or": [{"status": "active"}, {"status": {"$exists": False}}]},
            {"email": 1},
        ) if row.get("email")]
        notification_sent, notification_detail = await _send_access_notifications(
            admin_emails,
            "New product manager access request",
            f"{payload.name.strip()} ({email}) requested product manager access.",
            "A new access request is waiting for review in the NEXORA admin dashboard.",
        )
    return {"message": message,
            "notification_sent": notification_sent,
            "notification_detail": notification_detail,
            "user": {"id": user_id, "email": email, "name": payload.name, "role": payload.role, "status": account_status}}


def _send_access_email(settings: Any, recipient: str, subject: str, summary: str, detail: str) -> None:
    if not all((settings.smtp_host, settings.smtp_user, settings.smtp_password, settings.mail_from)):
        raise RuntimeError("Email delivery is not configured")
    safe_summary = html.escape(summary)
    safe_detail = html.escape(detail)
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.mail_from
    message["To"] = recipient
    message.set_content(f"{summary}\n\n{detail}\n\nNEXORA Product Intelligence")
    message.add_alternative(
        f"""<html><body style="margin:0;background:#f4f7fc;padding:32px;font-family:Arial,sans-serif;color:#17243b">
        <div style="max-width:560px;margin:auto;background:#fff;border:1px solid #e2e8f2;border-radius:16px;overflow:hidden">
        <div style="background:#101b32;padding:24px 28px;color:#fff"><b style="font-size:20px">✦ NEXORA</b>
        <div style="color:#a9b8d5;margin-top:6px">Product Intelligence</div></div>
        <div style="padding:28px"><h1 style="font-size:20px;margin:0 0 12px">{safe_summary}</h1>
        <p style="color:#64748b;line-height:1.6">{safe_detail}</p></div></div></body></html>""",
        subtype="html",
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)


async def _send_access_notifications(
    recipients: list[str], subject: str, summary: str, detail: str,
) -> tuple[bool, str]:
    if not recipients:
        return False, "No active administrator email address is available; the request remains in the admin dashboard."
    settings = get_settings()
    failures: list[str] = []
    sent = 0
    for recipient in recipients:
        try:
            await asyncio.to_thread(_send_access_email, settings, recipient, subject, summary, detail)
            sent += 1
        except (RuntimeError, OSError, smtplib.SMTPException) as exc:
            log.warning("Access notification email could not be sent to %s: %s", recipient, exc)
            failures.append(str(exc))
    if sent == len(recipients):
        return True, f"Email sent to {sent} administrator(s)."
    if sent:
        return True, f"Email sent to {sent} of {len(recipients)} administrators; some notifications failed."
    return False, failures[0] if failures else "Email delivery failed."


@app.post("/api/auth/login")
async def login(payload: LoginPayload):
    user = await database.require().users.find_one({"_id": payload.email.lower()})
    if user and user.get("role") == "analyst" and user.get("status") == "pending_approval":
        raise HTTPException(403, "This analyst account is awaiting administrator approval.")
    if not user or user.get("status", "active") != "active" or not user.get("password_hash") or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(401, "Invalid email or password")
    actual_role = user.get("role", "user")
    if actual_role != payload.role:
        raise HTTPException(403, f"This account is not registered as {payload.role}.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge_id = secrets.token_urlsafe(32)
    await database.require().login_challenges.insert_one({
        "_id": challenge_id, "user_id": user["_id"], "code_hash": _token_digest(code),
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=10), "attempts": 0,
    })
    try:
        await asyncio.to_thread(_send_login_code_email, get_settings(), user["email"], code)
    except RuntimeError as exc:
        await database.require().login_challenges.delete_one({"_id": challenge_id})
        raise HTTPException(503, str(exc)) from exc
    return {"challenge_id": challenge_id, "email": user["email"], "message": "Verification code sent"}


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _is_expired(expires_at: datetime) -> bool:
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at <= datetime.now(timezone.utc)


def _send_login_code_email(settings: Any, recipient: str, code: str) -> None:
    if not all((settings.smtp_host, settings.smtp_user, settings.smtp_password, settings.mail_from)):
        raise RuntimeError("Email delivery is not configured")
    message = EmailMessage()
    message["Subject"] = "Your NEXORA sign-in code"
    message["From"] = settings.mail_from
    message["To"] = recipient
    message.set_content(f"Your NEXORA verification code is {code}. It expires in 10 minutes.")
    message.add_alternative(
        f"""<html><body style="margin:0;background:#f5f7fb;padding:32px;font-family:Arial,sans-serif;color:#172033">
        <div style="max-width:560px;margin:auto;background:#fff;border:1px solid #e3e8f0;border-radius:16px;overflow:hidden">
        <div style="background:#172554;padding:28px 32px;color:#fff"><b style="font-size:20px">✦ NEXORA</b>
        <div style="opacity:.75;margin-top:8px">Product Intelligence</div></div>
        <div style="padding:32px"><p style="font-size:16px">Use this code to finish signing in:</p>
        <div style="letter-spacing:10px;font-size:34px;font-weight:700;color:#3155c8;text-align:center;padding:20px;background:#f1f4ff;border-radius:12px">{code}</div>
        <p style="color:#68758a">This code expires in 10 minutes. If you did not try to sign in, you can safely ignore this email.</p>
        </div></div></body></html>""", subtype="html")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)


def _send_reset_email(settings: Any, recipient: str, token: str) -> None:
    if not all((settings.smtp_host, settings.smtp_user, settings.smtp_password, settings.mail_from)):
        raise RuntimeError("SMTP settings are incomplete")
    message = EmailMessage()
    message["Subject"] = "Reset your NEXORA password"
    message["From"] = settings.mail_from
    message["To"] = recipient
    message.set_content(
        f"Reset your NEXORA password using this link:\n\n"
        f"{settings.frontend_url}/?reset_token={token}\n\n"
        "This link expires in 30 minutes. If you did not request it, ignore this email."
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)


@app.post("/api/auth/forgot-password")
async def forgot_password(payload: ForgotPasswordPayload):
    db = database.require()
    user = await db.users.find_one({"_id": payload.email.lower()})
    response = {"message": "If an account exists, a reset email has been sent."}
    if not user or user.get("email_verified") is False:
        return response
    token = secrets.token_urlsafe(48)
    await db.password_resets.insert_one({
        "_id": _token_digest(token), "user_id": user["_id"],
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=30),
    })
    try:
        await asyncio.to_thread(_send_reset_email, get_settings(), user["email"], token)
    except RuntimeError as exc:
        await db.password_resets.delete_one({"_id": _token_digest(token)})
        raise HTTPException(503, str(exc)) from exc
    return response


@app.post("/api/auth/reset-password")
async def reset_password(payload: ResetPasswordPayload):
    db = database.require()
    reset = await db.password_resets.find_one_and_delete({
        "_id": _token_digest(payload.token), "expires_at": {"$gt": datetime.now(timezone.utc)}
    })
    if not reset:
        raise HTTPException(400, "Reset link is invalid or expired")
    await db.users.update_one(
        {"_id": reset["user_id"]},
        {"$set": {"password_hash": hash_password(payload.password), "email_verified": True}},
    )
    return {"message": "Password updated successfully"}


@app.post("/api/auth/verify-login")
async def verify_login(payload: VerifyLoginPayload):
    db = database.require()
    challenge = await db.login_challenges.find_one({"_id": payload.challenge_id})
    if not challenge or _is_expired(challenge["expires_at"]):
        raise HTTPException(401, "Verification code expired. Please sign in again.")
    if challenge.get("attempts", 0) >= 5:
        raise HTTPException(429, "Too many attempts. Please sign in again.")
    if not secrets.compare_digest(challenge["code_hash"], _token_digest(payload.code)):
        await db.login_challenges.update_one({"_id": payload.challenge_id}, {"$inc": {"attempts": 1}})
        raise HTTPException(401, "Incorrect verification code")
    await db.login_challenges.delete_one({"_id": payload.challenge_id})
    await db.users.update_one({"_id": challenge["user_id"]}, {"$set": {"email_verified": True}})
    user = await db.users.find_one({"_id": challenge["user_id"]})
    if not user:
        raise HTTPException(401, "User no longer exists")
    return {"access_token": create_token(user["_id"]), "token_type": "bearer",
            "user": {"id": user["_id"], "email": user["email"], "name": user["name"],
                     "role": user.get("role", "user"), "status": user.get("status", "active")}}


def _oauth_configured(provider: str, settings: Any) -> bool:
    if provider == "google":
        return bool(settings.google_client_id and settings.google_client_secret)
    return bool(settings.microsoft_client_id and settings.microsoft_client_secret)


@app.get("/api/auth/providers")
async def auth_providers():
    settings = get_settings()
    return {
        "google": _oauth_configured("google", settings),
        "microsoft": _oauth_configured("microsoft", settings),
    }


def _valid_microsoft_issuer(claims: dict[str, Any], configured_tenant: str) -> bool:
    tenant_claim = claims.get("tid")
    try:
        tenant_id = str(UUID(tenant_claim))
    except (ValueError, TypeError, AttributeError):
        return False
    if claims.get("iss") != f"https://login.microsoftonline.com/{tenant_id}/v2.0":
        return False
    if configured_tenant.lower() in {"common", "organizations", "consumers"}:
        return True
    try:
        return str(UUID(configured_tenant)) == tenant_id
    except (ValueError, TypeError, AttributeError):
        return False


async def _oauth_account(
    provider: str,
    subject: str,
    email: str,
    name: str,
    email_verified: bool,
    role: str,
    flow: str,
) -> tuple[dict[str, Any], bool]:
    db = database.require()
    identity = await db.oauth_identities.find_one({"provider": provider, "subject": subject})
    created = False

    if identity:
        user = await db.users.find_one({"_id": identity["user_id"]})
        if not user:
            raise HTTPException(401, "account_not_found")
    else:
        user = await db.users.find_one({"_id": email})
        if user:
            if not email_verified:
                raise HTTPException(409, "account_conflict")
            await db.users.update_one({"_id": user["_id"]}, {"$set": {"email_verified": True}})
            user["email_verified"] = True
        else:
            if flow != "register":
                raise HTTPException(404, "account_not_found")
            if role == "admin":
                raise HTTPException(403, "admin_registration_disabled")

            now = datetime.now(timezone.utc)
            status = "pending_approval" if role == "analyst" else "active"
            user = {
                "_id": email,
                "email": email,
                "name": name,
                "role": role,
                "status": status,
                "email_verified": email_verified,
                "created_at": now,
                "updated_at": now,
            }
            try:
                await db.users.insert_one(user)
            except DuplicateKeyError:
                user = await db.users.find_one({"_id": email})
                if not user or not email_verified:
                    raise HTTPException(409, "account_conflict")
            else:
                workspace_id = ObjectId()
                await db.workspaces.insert_one({
                    "_id": workspace_id,
                    "name": f"{name}'s workspace",
                    "description": "",
                    "owner_id": email,
                    "created_at": now,
                })
                membership = {
                    "workspace_id": str(workspace_id),
                    "user_id": email,
                    "role": "analyst" if role == "analyst" else "owner",
                }
                if role == "analyst":
                    membership["permissions"] = list(ANALYST_WORKSPACE_PERMISSIONS)
                await db.workspace_members.insert_one(membership)
                created = True

        try:
            await db.oauth_identities.insert_one({
                "provider": provider,
                "subject": subject,
                "user_id": user["_id"],
                "created_at": datetime.now(timezone.utc),
            })
        except DuplicateKeyError:
            identity = await db.oauth_identities.find_one({"provider": provider, "subject": subject})
            if not identity:
                raise
            user = await db.users.find_one({"_id": identity["user_id"]})
            if not user:
                raise HTTPException(401, "account_not_found")

    if user.get("role", "user") != role:
        raise HTTPException(403, "account_role_mismatch")
    return user, created


@app.get("/api/auth/oauth/{provider}")
async def start_oauth(
    request: Request,
    provider: Literal["google", "microsoft"],
    flow: Literal["signin", "register"] = "signin",
    role: Literal["user", "analyst", "admin"] = "user",
):
    settings = get_settings()
    if role == "admin" and flow == "register":
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=admin_registration_disabled",
            status_code=303,
        )
    if not _oauth_configured(provider, settings):
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=provider_not_configured",
            status_code=303,
        )

    state = secrets.token_urlsafe(32)
    await database.require().oauth_states.insert_one({
        "_id": state,
        "provider": provider,
        "role": role,
        "flow": flow,
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
    })
    callback_url = f"{settings.backend_public_url}/api/auth/oauth/{provider}/callback"
    return await oauth.create_client(provider).authorize_redirect(request, callback_url, state=state)


@app.get("/api/auth/oauth/{provider}/callback")
async def oauth_callback(request: Request, provider: Literal["google", "microsoft"]):
    settings = get_settings()
    state = request.query_params.get("state", "")
    auth_state = await database.require().oauth_states.find_one_and_delete({
        "_id": state,
        "provider": provider,
        "expires_at": {"$gt": datetime.now(timezone.utc)},
    })
    if not auth_state:
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=oauth_state_invalid",
            status_code=303,
        )
    if request.query_params.get("error"):
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=provider_cancelled",
            status_code=303,
        )

    try:
        client = oauth.create_client(provider)
        if provider == "microsoft":
            token = await client.authorize_access_token(
                request,
                claims_options={"iss": {"essential": True}},
            )
        else:
            token = await client.authorize_access_token(request)
        claims = token.get("userinfo")
        if not isinstance(claims, dict):
            claims = await client.userinfo(token=token)
    except (OAuthError, JoseError, httpx.HTTPError, KeyError, ValueError) as exc:
        log.warning("OAuth authentication failed provider=%s error_type=%s", provider, type(exc).__name__)
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=provider_auth_failed",
            status_code=303,
        )

    if not isinstance(claims, dict):
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=provider_auth_failed",
            status_code=303,
        )
    if provider == "microsoft" and not _valid_microsoft_issuer(
        claims, settings.microsoft_tenant_id,
    ):
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=provider_auth_failed",
            status_code=303,
        )

    subject = claims.get("sub")
    email = claims.get("email")
    if not isinstance(subject, str) or not subject or not isinstance(email, str):
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=email_not_available",
            status_code=303,
        )
    try:
        email = str(email_validator.validate_python(email)).lower()
    except ValidationError:
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=email_not_available",
            status_code=303,
        )
    email_verified = claims.get("email_verified") is True
    if provider == "google" and not email_verified:
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=email_not_verified",
            status_code=303,
        )
    name = claims.get("name")
    name = name.strip()[:120] if isinstance(name, str) and name.strip() else email.split("@", 1)[0]

    try:
        user, created = await _oauth_account(
            provider,
            subject,
            email,
            name,
            email_verified,
            auth_state["role"],
            auth_state["flow"],
        )
    except HTTPException as exc:
        known_errors = {
            "account_not_found", "account_conflict", "account_role_mismatch",
            "admin_registration_disabled",
        }
        error = exc.detail if exc.detail in known_errors else "provider_auth_failed"
        return RedirectResponse(f"{settings.frontend_url}/#oauth_error={error}", status_code=303)

    if created and user.get("role") == "analyst":
        db = database.require()
        admin_emails = [
            row["email"] async for row in db.users.find(
                {"role": "admin", "$or": [{"status": "active"}, {"status": {"$exists": False}}]},
                {"email": 1},
            ) if row.get("email")
        ]
        await _send_access_notifications(
            admin_emails,
            "New product manager access request",
            f"{name} ({email}) requested product manager access through {provider}.",
            "A new access request is waiting for review in the NEXORA admin dashboard.",
        )

    if user.get("status", "active") == "pending_approval":
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=account_awaiting_approval",
            status_code=303,
        )
    if user.get("status", "active") != "active":
        return RedirectResponse(
            f"{settings.frontend_url}/#oauth_error=account_inactive",
            status_code=303,
        )

    code = secrets.token_urlsafe(48)
    await database.require().oauth_codes.insert_one({
        "_id": _token_digest(code),
        "user_id": user["_id"],
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=1),
    })
    return RedirectResponse(
        f"{settings.frontend_url}/#oauth_code={quote(code, safe='')}",
        status_code=303,
    )


@app.post("/api/auth/oauth/exchange")
async def exchange_oauth_code(payload: OAuthCodePayload):
    db = database.require()
    grant = await db.oauth_codes.find_one_and_delete({
        "_id": _token_digest(payload.code),
        "expires_at": {"$gt": datetime.now(timezone.utc)},
    })
    if not grant:
        raise HTTPException(401, "OAuth sign-in has expired. Please try again.")
    user = await db.users.find_one({"_id": grant["user_id"]})
    if not user or user.get("status", "active") != "active":
        raise HTTPException(401, "This account is not active.")
    return {
        "access_token": create_token(user["_id"]),
        "token_type": "bearer",
        "user": {
            "id": user["_id"],
            "email": user["email"],
            "name": user["name"],
            "role": user.get("role", "user"),
            "status": user.get("status", "active"),
        },
    }


@app.post("/api/auth/resend-login")
async def resend_login(payload: ResendLoginPayload):
    db = database.require()
    challenge = await db.login_challenges.find_one({"_id": payload.challenge_id})
    if not challenge or _is_expired(challenge["expires_at"]):
        raise HTTPException(401, "Verification session expired. Please sign in again.")
    user = await db.users.find_one({"_id": challenge["user_id"]})
    if not user:
        raise HTTPException(401, "User no longer exists")
    code = f"{secrets.randbelow(1_000_000):06d}"
    await db.login_challenges.update_one(
        {"_id": payload.challenge_id},
        {"$set": {"code_hash": _token_digest(code), "expires_at": datetime.now(timezone.utc) + timedelta(minutes=10), "attempts": 0}},
    )
    try:
        await asyncio.to_thread(_send_login_code_email, get_settings(), user["email"], code)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"message": "A new verification code was sent"}


@app.get("/api/auth/me")
async def me(user: dict = Depends(current_user)):
    role = user.get("role", "user")
    return {"id": user["_id"], "email": user["email"], "name": user["name"],
            "role": role, "status": user.get("status", "active"),
            "feedback_limit": _feedback_limit(user), "copilot_feedback_limit": _feedback_limit(user)}


@app.get("/api/analyst/overview")
async def analyst_overview(user: dict = Depends(current_user)):
    if user.get("role") not in {"analyst", "admin"}:
        raise HTTPException(403, "Analyst access required")
    db = database.require()
    if user.get("role") == "admin":
        workspace_ids = [str(item["_id"]) async for item in db.workspaces.find({}, {"_id": 1})]
    else:
        workspace_ids = [item["workspace_id"] async for item in db.workspace_members.find({"user_id": user["_id"]})]
    feedback_count = await db.feedback.count_documents({"workspace_id": {"$in": workspace_ids}})
    return {
        "role": user.get("role"),
        "feedback_limit": _feedback_limit(user),
        "feedback_used": feedback_count,
        "workspace_count": len(workspace_ids),
        "permissions": user.get("permissions", ["*"] if user.get("role") == "admin" else []),
    }


@app.get("/api/admin/overview")
async def admin_overview(_: dict = Depends(require_admin)):
    db = database.require()
    users = db.users
    return {
        "users": await users.count_documents({}),
        "active_users": await users.count_documents({"status": "active"}),
        "analysts": await users.count_documents({"role": "analyst"}),
        "pending_analysts": await users.count_documents({"role": "analyst", "status": "pending_approval"}),
        "workspaces": await db.workspaces.count_documents({}),
        "feedback": await db.feedback.count_documents({}),
        "audit_events": await db.audit_logs.count_documents({}),
    }


@app.get("/api/admin/health")
async def admin_health(_: dict = Depends(require_admin)):
    db_status = "ok"
    try:
        await database.require().command("ping")
    except (RuntimeError, PyMongoError) as exc:
        log.warning("Admin health check could not reach MongoDB: %s", exc)
        db_status = "unavailable"

    ai_status = "ok"
    ai_version = None
    try:
        ai_health = await AIServiceClient().health()
        ai_version = ai_health.get("version")
        if ai_health.get("status") != "ok":
            ai_status = "unavailable"
    except AIServiceError as exc:
        log.warning("Admin health check could not reach AI service: %s", exc)
        ai_status = "unavailable"

    return {
        "status": "ok" if db_status == "ok" and ai_status == "ok" else "degraded",
        "database": db_status,
        "ai_service": ai_status,
        "ai_version": ai_version,
    }


@app.get("/api/admin/audit-logs")
async def admin_audit_logs(limit: int = 50, _: dict = Depends(require_admin)):
    if limit < 1 or limit > 200:
        raise HTTPException(422, "limit must be between 1 and 200")
    cursor = database.require().audit_logs.find({}).sort("created_at", -1).limit(limit)
    return [{"action": row.get("action"), "actor_id": row.get("actor_id"),
             "target_id": row.get("target_id"), "details": row.get("details", {}),
             "created_at": row.get("created_at")} async for row in cursor]


async def _audit(action: str, actor: dict[str, Any], target_id: str, details: dict[str, Any] | None = None) -> None:
    await database.require().audit_logs.insert_one({
        "action": action, "actor_id": actor["_id"], "target_id": target_id,
        "details": details or {}, "created_at": datetime.now(timezone.utc),
    })


@app.get("/api/admin/analysts/pending")
async def pending_analysts(_: dict = Depends(require_admin)):
    rows = database.require().users.find({"role": "analyst", "status": "pending_approval"})
    return [{"id": row["_id"], "name": row.get("name", ""), "email": row.get("email", ""),
             "status": row.get("status"), "created_at": row.get("created_at")} async for row in rows]


@app.get("/api/admin/analysts")
async def list_analysts(_: dict = Depends(require_admin)):
    rows = database.require().users.find({"role": "analyst"})
    result = []
    async for row in rows:
        memberships = database.require().workspace_members.find({"user_id": row["_id"]})
        result.append({"id": row["_id"], "name": row.get("name", ""), "email": row.get("email", ""),
                       "status": row.get("status", "pending_approval"),
                       "permissions": row.get("permissions", []),
                       "workspace_ids": [item["workspace_id"] async for item in memberships]})
    return result


@app.post("/api/admin/analysts")
async def create_analyst(payload: AnalystCreatePayload, admin: dict = Depends(require_admin)):
    db = database.require()
    email = payload.email.lower()
    user = await db.users.find_one({"_id": email})
    if not user:
        raise HTTPException(404, "The analyst must create a normal account before approval")
    now = datetime.now(timezone.utc)
    await db.users.update_one({"_id": email}, {"$set": {
        "role": "analyst", "status": "pending_approval", "permissions": payload.permissions,
        "updated_at": now,
    }})
    for workspace_id in payload.workspace_ids:
        if not ObjectId.is_valid(workspace_id) or not await db.workspaces.find_one({"_id": ObjectId(workspace_id)}):
            raise HTTPException(404, f"Workspace not found: {workspace_id}")
        await db.workspace_members.update_one(
            {"workspace_id": workspace_id, "user_id": email},
            {"$set": {"role": "analyst", "permissions": payload.permissions}},
            upsert=True,
        )
    await _audit("analyst.created", admin, email, {"workspace_ids": payload.workspace_ids})
    return {"id": email, "status": "pending_approval"}


@app.post("/api/admin/analysts/{analyst_id}/approve")
async def approve_analyst(analyst_id: str, admin: dict = Depends(require_admin)):
    db = database.require()
    result = await db.users.update_one({"_id": analyst_id, "role": "analyst"},
                                       {"$set": {"status": "active", "approved_by": admin["_id"],
                                                 "approved_at": datetime.now(timezone.utc)}})
    if not result.matched_count:
        raise HTTPException(404, "Analyst request not found")
    await _audit("analyst.approved", admin, analyst_id)
    user = await db.users.find_one({"_id": analyst_id}, {"email": 1, "name": 1})
    notification_sent, notification_detail = await _send_access_notifications(
        [user["email"]] if user and user.get("email") else [],
        "Your NEXORA product manager request was approved",
        "Your product manager access is approved.",
        "You can now sign in to NEXORA and open your assigned product workspace.",
    )
    return {"id": analyst_id, "status": "active", "notification_sent": notification_sent,
            "notification_detail": notification_detail}


@app.post("/api/admin/analysts/{analyst_id}/reject")
async def reject_analyst(analyst_id: str, admin: dict = Depends(require_admin)):
    db = database.require()
    result = await db.users.update_one({"_id": analyst_id, "role": "analyst"},
                                       {"$set": {"status": "rejected", "updated_at": datetime.now(timezone.utc)}})
    if not result.matched_count:
        raise HTTPException(404, "Analyst request not found")
    await _audit("analyst.rejected", admin, analyst_id)
    user = await db.users.find_one({"_id": analyst_id}, {"email": 1, "name": 1})
    notification_sent, notification_detail = await _send_access_notifications(
        [user["email"]] if user and user.get("email") else [],
        "An update on your NEXORA product manager request",
        "Your product manager access request was not approved.",
        "Contact your NEXORA administrator if you have questions about this decision.",
    )
    return {"id": analyst_id, "status": "rejected", "notification_sent": notification_sent,
            "notification_detail": notification_detail}


@app.patch("/api/admin/analysts/{analyst_id}/status")
async def update_analyst_status(analyst_id: str, payload: AnalystStatusPayload, admin: dict = Depends(require_admin)):
    result = await database.require().users.update_one({"_id": analyst_id, "role": "analyst"},
                                                        {"$set": {"status": payload.status, "updated_at": datetime.now(timezone.utc)}})
    if not result.matched_count:
        raise HTTPException(404, "Analyst not found")
    await _audit("analyst.status_changed", admin, analyst_id, {"status": payload.status})
    return {"id": analyst_id, "status": payload.status}


@app.patch("/api/admin/analysts/{analyst_id}/permissions")
async def update_analyst_permissions(analyst_id: str, payload: AnalystPermissionsPayload, admin: dict = Depends(require_admin)):
    db = database.require()
    result = await db.users.update_one({"_id": analyst_id, "role": "analyst"},
                                       {"$set": {"permissions": payload.permissions, "updated_at": datetime.now(timezone.utc)}})
    if not result.matched_count:
        raise HTTPException(404, "Analyst not found")
    await db.workspace_members.update_many({"user_id": analyst_id}, {"$set": {"permissions": payload.permissions}})
    await _audit("analyst.permissions_changed", admin, analyst_id, {"permissions": payload.permissions})
    return {"id": analyst_id, "permissions": payload.permissions}


@app.put("/api/admin/analysts/{analyst_id}/workspaces")
async def update_analyst_workspaces(analyst_id: str, payload: AnalystWorkspacesPayload, admin: dict = Depends(require_admin)):
    db = database.require()
    if not await db.users.find_one({"_id": analyst_id, "role": "analyst"}):
        raise HTTPException(404, "Analyst not found")
    for workspace_id in payload.workspace_ids:
        if not ObjectId.is_valid(workspace_id) or not await db.workspaces.find_one({"_id": ObjectId(workspace_id)}):
            raise HTTPException(404, f"Workspace not found: {workspace_id}")
    await db.workspace_members.delete_many({"user_id": analyst_id})
    if payload.workspace_ids:
        permissions = (await db.users.find_one({"_id": analyst_id})).get("permissions", [])
        await db.workspace_members.insert_many([{"workspace_id": workspace_id, "user_id": analyst_id,
                                                  "role": "analyst", "permissions": permissions}
                                                 for workspace_id in payload.workspace_ids])
    await _audit("analyst.workspaces_changed", admin, analyst_id, {"workspace_ids": payload.workspace_ids})
    return {"id": analyst_id, "workspace_ids": payload.workspace_ids}


@app.delete("/api/admin/analysts/{analyst_id}")
async def remove_analyst(analyst_id: str, admin: dict = Depends(require_admin)):
    result = await database.require().users.delete_one({"_id": analyst_id, "role": "analyst"})
    if not result.deleted_count:
        raise HTTPException(404, "Analyst not found")
    await database.require().workspace_members.delete_many({"user_id": analyst_id})
    await _audit("analyst.removed", admin, analyst_id)
    return {"id": analyst_id, "removed": True}


@app.get("/api/workspaces")
async def list_workspaces(user: dict = Depends(current_user)):
    if user.get("role") == "admin":
        rows = database.require().workspaces.find({})
        return [_public_workspace(x) async for x in rows]
    memberships = database.require().workspace_members.find({"user_id": user["_id"]})
    ids = [m["workspace_id"] async for m in memberships]
    rows = database.require().workspaces.find({"_id": {"$in": [ObjectId(x) for x in ids]}})
    return [_public_workspace(x) async for x in rows]


@app.post("/api/workspaces")
async def create_workspace(payload: WorkspacePayload, user: dict = Depends(current_user)):
    item = {"name": payload.name.strip(), "description": payload.description.strip(), "owner_id": user["_id"],
            "created_at": datetime.now(timezone.utc)}
    result = await database.require().workspaces.insert_one(item)
    item["_id"] = result.inserted_id
    await database.require().workspace_members.insert_one({"workspace_id": str(result.inserted_id), "user_id": user["_id"], "role": "owner"})
    return _public_workspace(item)


@app.put("/api/workspaces/{workspace_id}")
async def update_workspace(workspace_id: str, payload: WorkspacePayload, user: dict = Depends(current_user)):
    membership = await _workspace(workspace_id, user)
    if membership.get("role") not in {"owner", "admin"} and user.get("role") != "admin":
        raise HTTPException(403, "Workspace owner access required")
    result = await database.require().workspaces.update_one(
        {"_id": ObjectId(workspace_id)},
        {"$set": {"name": payload.name.strip(), "description": payload.description.strip(),
                  "updated_at": datetime.now(timezone.utc)}},
    )
    if not result.matched_count:
        raise HTTPException(404, "Workspace not found")
    item = await database.require().workspaces.find_one({"_id": ObjectId(workspace_id)})
    return _public_workspace(item)


@app.post("/api/workspaces/{workspace_id}/feedback/import")
async def import_feedback(workspace_id: str, file: UploadFile = File(...), user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.write")
    raw = await file.read()
    if len(raw) > 25 * 1024 * 1024:
        raise HTTPException(413, "File is too large")
    try:
        text = raw.decode("utf-8-sig")
        if file.filename and file.filename.lower().endswith(".csv"):
            reader = csv.DictReader(io.StringIO(text))
            if not reader.fieldnames or not any(name and name.strip() for name in reader.fieldnames):
                raise ValueError
            rows = list(reader)
        else:
            rows = json.loads(text)
        if isinstance(rows, dict):
            rows = rows.get("records", [])
        if not isinstance(rows, list):
            raise ValueError
    except (UnicodeDecodeError, ValueError, TypeError, json.JSONDecodeError):
        raise HTTPException(422, "Upload a UTF-8 CSV or JSON array")
    settings = get_settings()
    if len(rows) > settings.max_import_records:
        raise HTTPException(413, f"Too many records (max {settings.max_import_records})")
    existing_count = await database.require().feedback.count_documents({"workspace_id": workspace_id})
    if existing_count + len(rows) > _feedback_limit(user):
        raise HTTPException(413, f"This {user.get('role', 'user')} account can store at most {_feedback_limit(user)} feedback records per workspace")
    accepted = rejected = duplicates = 0
    collection = database.require().feedback
    for row in rows:
        if not isinstance(row, dict):
            rejected += 1
            continue
        normalized = {str(key).strip().lower(): value for key, value in row.items() if key is not None}
        text_value = str(
            normalized.get("text")
            or normalized.get("comment")
            or normalized.get("feedback")
            or normalized.get("feedback_text")
            or normalized.get("message")
            or ""
        ).strip()
        if not text_value:
            rejected += 1
            continue
        source = str(normalized.get("source") or normalized.get("source_type") or "import").strip()[:64]
        product_id = str(normalized.get("product_id") or normalized.get("product_path") or "").strip()[:128] or None
        customer_segment = str(normalized.get("customer_segment") or normalized.get("segment") or "").strip()[:80] or None
        dedupe_key = f"{text_value.lower()}|{source}" + (f"|{product_id}" if product_id else "")
        dedupe = hashlib.sha256(dedupe_key.encode()).hexdigest()
        modified_at = datetime.now(timezone.utc)
        item = {"workspace_id": workspace_id, "id": str(row.get("id") or uuid4().hex), "text": text_value,
                "source": source, "product_id": product_id, "customer_segment": customer_segment, "dedupe_key": dedupe,
                "imported_at": modified_at, "updated_at": modified_at}
        timestamp = normalized.get("timestamp") or normalized.get("created_at") or normalized.get("date")
        if timestamp:
            try: item["timestamp"] = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
            except ValueError: pass
        rating = normalized.get("rating")
        if rating not in (None, ""):
            try:
                parsed_rating = float(rating)
                if not 1 <= parsed_rating <= 5:
                    raise ValueError
                item["rating"] = parsed_rating
            except (TypeError, ValueError):
                rejected += 1
                continue
        try:
            await collection.insert_one(item)
            accepted += 1
        except DuplicateKeyError:
            duplicates += 1
    return {"accepted": accepted, "rejected": rejected, "duplicates": duplicates}


@app.post("/api/workspaces/{workspace_id}/feedback/validate")
async def validate_feedback(workspace_id: str, file: UploadFile = File(...), user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.write")
    raw = await file.read()
    if len(raw) > 25 * 1024 * 1024:
        raise HTTPException(413, "File is too large")
    try:
        text = raw.decode("utf-8-sig")
        if file.filename and file.filename.lower().endswith(".csv"):
            reader = csv.DictReader(io.StringIO(text))
            if not reader.fieldnames or not any(name and name.strip() for name in reader.fieldnames):
                raise ValueError
            rows = list(reader)
        else:
            rows = json.loads(text)
        if isinstance(rows, dict):
            rows = rows.get("records", [])
        if not isinstance(rows, list):
            raise ValueError
    except (UnicodeDecodeError, ValueError, TypeError, json.JSONDecodeError):
        raise HTTPException(422, "Upload a UTF-8 CSV or JSON array")
    if len(rows) > get_settings().max_import_records:
        raise HTTPException(413, f"Too many records (max {get_settings().max_import_records})")
    existing = {item["dedupe_key"] async for item in database.require().feedback.find(
        {"workspace_id": workspace_id}, {"dedupe_key": 1}) if item.get("dedupe_key")}
    prepared: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    duplicates = 0
    seen: set[str] = set()
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            invalid.append({"row": index, "reason": "Row must be an object"})
            continue
        normalized = {str(key).strip().lower(): value for key, value in row.items() if key is not None}
        text_value = str(normalized.get("text") or normalized.get("comment") or normalized.get("feedback")
                           or normalized.get("feedback_text") or normalized.get("message") or "").strip()
        if not text_value:
            invalid.append({"row": index, "reason": "Feedback text is required"})
            continue
        source = str(normalized.get("source") or normalized.get("source_type") or "import").strip()[:64]
        product_id = str(normalized.get("product_id") or normalized.get("product_path") or "").strip()[:128] or None
        customer_segment = str(normalized.get("customer_segment") or normalized.get("segment") or "").strip()[:80] or None
        dedupe_key = f"{text_value.lower()}|{source}" + (f"|{product_id}" if product_id else "")
        dedupe = hashlib.sha256(dedupe_key.encode()).hexdigest()
        if dedupe in existing or dedupe in seen:
            duplicates += 1
            continue
        rating = normalized.get("rating")
        if rating not in (None, ""):
            try:
                parsed_rating = float(rating)
                if not 1 <= parsed_rating <= 5:
                    raise ValueError
            except (TypeError, ValueError):
                invalid.append({"row": index, "reason": "Rating must be between 1 and 5"})
                continue
        seen.add(dedupe)
        prepared.append({"workspace_id": workspace_id, "id": str(row.get("id") or uuid4().hex),
                         "text": text_value, "source": source, "product_id": product_id,
                         "customer_segment": customer_segment, "dedupe_key": dedupe,
                         "rating": float(rating) if rating not in (None, "") else None})
    existing_count = await database.require().feedback.count_documents({"workspace_id": workspace_id})
    if existing_count + len(prepared) > _feedback_limit(user):
        raise HTTPException(413, f"This {user.get('role', 'user')} account can store at most {_feedback_limit(user)} feedback records per workspace")
    batch_id = uuid4().hex
    try:
        await database.require().feedback_imports.insert_one({
            "_id": batch_id, "workspace_id": workspace_id, "user_id": user["_id"], "status": "validated",
            "rows": prepared, "created_at": datetime.now(timezone.utc),
        })
    except (PyMongoError, RuntimeError) as exc:
        log.exception("Unable to persist feedback import validation for workspace=%s", workspace_id)
        raise HTTPException(503, _storage_error_detail("Feedback import validation persistence", exc)) from exc
    return {"import_id": batch_id, "total": len(rows), "valid": len(prepared), "invalid": len(invalid),
            "duplicates": duplicates, "errors": invalid[:100],
            "sample": [{"id": item["id"], "text": item["text"], "source": item["source"]} for item in prepared[:10]]}


@app.post("/api/workspaces/{workspace_id}/feedback/import/confirm")
async def confirm_feedback_import(workspace_id: str, payload: ImportConfirmPayload, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.write")
    db = database.require()
    batch = await db.feedback_imports.find_one({"_id": payload.import_id, "workspace_id": workspace_id,
                                                "user_id": user["_id"], "status": "validated"})
    if not batch:
        raise HTTPException(404, "Import validation not found or already confirmed")
    now = datetime.now(timezone.utc)
    accepted = duplicates = 0
    try:
        for item in batch.get("rows", []):
            item = {**item, "imported_at": now, "updated_at": now}
            item.pop("_id", None)
            item.pop("rating", None) if item.get("rating") is None else None
            try:
                await db.feedback.insert_one(item)
                accepted += 1
            except DuplicateKeyError:
                duplicates += 1
    except (PyMongoError, RuntimeError) as exc:
        log.exception("Unable to persist feedback import for workspace=%s", workspace_id)
        raise HTTPException(503, _storage_error_detail("Feedback import persistence", exc)) from exc
    try:
        await db.feedback_imports.update_one({"_id": payload.import_id}, {"$set": {
            "status": "confirmed", "confirmed_at": now, "accepted": accepted, "duplicates": duplicates,
        }})
    except (PyMongoError, RuntimeError) as exc:
        log.exception("Unable to finalize feedback import for workspace=%s", workspace_id)
        raise HTTPException(503, _storage_error_detail("Feedback import confirmation", exc)) from exc
    return {"import_id": payload.import_id, "accepted": accepted, "rejected": 0, "duplicates": duplicates}


@app.get("/api/workspaces/{workspace_id}/feedback/imports/{import_id}")
async def feedback_import_status(workspace_id: str, import_id: str, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.read")
    item = await database.require().feedback_imports.find_one({"_id": import_id, "workspace_id": workspace_id})
    if not item:
        raise HTTPException(404, "Import not found")
    return {"import_id": import_id, "status": item.get("status"), "total": len(item.get("rows", [])),
            "accepted": item.get("accepted", 0), "duplicates": item.get("duplicates", 0),
            "created_at": item.get("created_at"), "confirmed_at": item.get("confirmed_at")}


@app.delete("/api/workspaces/{workspace_id}/data")
async def delete_workspace_data(
    workspace_id: str,
    payload: DeleteWorkspaceDataPayload,
    user: dict = Depends(current_user),
):
    membership = await _workspace(workspace_id, user)
    if user.get("role") != "admin" and membership.get("role") not in {"owner", "admin"}:
        raise HTTPException(403, "Workspace owner or admin access is required to delete workspace data")
    db = database.require()
    await _audit("workspace.data_purge_requested", user, workspace_id, {"confirmation": payload.confirmation})
    lock_result = await db.workspaces.update_one(
        {"_id": ObjectId(workspace_id), "data_purge_lock": {"$ne": True}},
        {"$set": {"data_purge_lock": True}},
    )
    if lock_result.matched_count != 1:
        raise HTTPException(409, "Workspace data deletion is already in progress")
    collection_names = (
        "feedback", "feedback_imports", "analysis_runs", "analysis_jobs",
        "agent_runs", "prioritization_runs", "artifacts",
    )
    try:
        active_job = await db.analysis_jobs.find_one({
            "workspace_id": workspace_id, "status": {"$in": ["queued", "processing"]},
        })
        if active_job:
            raise HTTPException(409, "Wait for active analyses to finish before deleting workspace data")
        deleted_counts: dict[str, int] = {}
        for collection_name in collection_names:
            result = await getattr(db, collection_name).delete_many({"workspace_id": workspace_id})
            deleted_counts[collection_name] = result.deleted_count
        await _audit("workspace.data_purged", user, workspace_id, deleted_counts)
        return {"workspace_id": workspace_id, "deleted_counts": deleted_counts}
    finally:
        await db.workspaces.update_one(
            {"_id": ObjectId(workspace_id)},
            {"$unset": {"data_purge_lock": ""}},
        )


async def _records(workspace_id: str, limit: int = 20000) -> list[dict[str, Any]]:
    cursor = database.require().feedback.find({"workspace_id": workspace_id}).sort("imported_at", -1).limit(limit)
    return [_record(item) async for item in cursor]


def _workspace_filter_values(filters: WorkspaceFiltersPayload | dict[str, Any] | None) -> dict[str, Any]:
    if filters is None:
        return {}
    values = filters.model_dump(mode="json", exclude_none=True) if isinstance(filters, WorkspaceFiltersPayload) else filters
    return {key: value for key, value in values.items() if value not in (None, "")}


def _filter_feedback_records(records: list[dict[str, Any]], filters: dict[str, Any]) -> list[dict[str, Any]]:
    date_from = filters.get("date_from")
    date_to = filters.get("date_to")
    if isinstance(date_from, str):
        date_from = date.fromisoformat(date_from)
    if isinstance(date_to, str):
        date_to = date.fromisoformat(date_to)
    filtered = []
    for record in records:
        if filters.get("product_id") and record.get("product_id") != filters["product_id"]:
            continue
        if filters.get("source") and record.get("source") != filters["source"]:
            continue
        if filters.get("customer_segment") and record.get("customer_segment") != filters["customer_segment"]:
            continue
        record_date = None
        timestamp = record.get("timestamp")
        if isinstance(timestamp, datetime):
            record_date = timestamp.date()
        elif isinstance(timestamp, str) and timestamp:
            try:
                record_date = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).date()
            except ValueError:
                record_date = None
        if date_from and (record_date is None or record_date < date_from):
            continue
        if date_to and (record_date is None or record_date > date_to):
            continue
        filtered.append(record)
    return filtered


async def _filtered_feedback_records(
    workspace_id: str,
    records: list[dict[str, Any]],
    filters: WorkspaceFiltersPayload | dict[str, Any] | None,
) -> list[dict[str, Any]]:
    values = _workspace_filter_values(filters)
    sentiment = values.pop("sentiment", None)
    selected = _filter_feedback_records(records, values)
    if sentiment and selected:
        analysis = await _run_analysis(workspace_id, selected)
        matching_ids = {
            str(item.get("id")) for item in analysis.get("records", [])
            if isinstance(item, dict) and item.get("label") == sentiment
        }
        selected = [record for record in selected if str(record.get("id")) in matching_ids]
    return selected


def _empty_filtered_overview(filters: dict[str, Any]) -> dict[str, Any]:
    return {
        "summary": {
            "received": 0, "analyzed": 0, "counts": {"positive": 0, "neutral": 0, "negative": 0},
            "percentages": {"positive": 0, "neutral": 0, "negative": 0},
        },
        "trend": {"buckets": []}, "themes": [], "product_groups": [],
        "aspects": [], "insights": [], "records": [], "filters": filters,
    }


def _rounded_percentages(counts: dict[str, int]) -> dict[str, float]:
    total = sum(counts.values())
    tenths = {label: count * 1000 / total if total else 0 for label, count in counts.items()}
    rounded = {label: int(value) for label, value in tenths.items()}
    remainder = 1000 - sum(rounded.values()) if total else 0
    order = sorted(counts, key=lambda label: tenths[label] - rounded[label], reverse=True)
    for label in order[:remainder]:
        rounded[label] += 1
    return {label: value / 10 for label, value in rounded.items()}


async def _persist_predictions(workspace_id: str, records: list[dict[str, Any]], analysis: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    run = analysis.get("run") or {}
    feedback_ids = {str(item.get("id")): item.get("feedback_id") for item in records}
    operations = []
    classified_ids: set[str] = set()
    for prediction in analysis.get("records", []):
        feedback_id = prediction.get("feedback_id") or feedback_ids.get(str(prediction.get("id")))
        if not feedback_id or prediction.get("label") not in {"positive", "neutral", "negative"}:
            continue
        classified_ids.add(str(feedback_id))
        operations.append(UpdateOne(
            {"workspace_id": workspace_id, "feedback_id": str(feedback_id)},
            {"$set": {
                "workspace_id": workspace_id, "feedback_id": str(feedback_id),
                "record_id": str(prediction.get("id", "")), "analysis_id": run.get("run_id"),
                "label": prediction["label"], "score": prediction.get("score"),
                "confidence": prediction.get("confidence"), "top_words": prediction.get("top_words", []),
                "updated_at": now,
            }},
            upsert=True,
        ))
    if not operations:
        raise HTTPException(502, "AI analysis returned no classifiable feedback predictions")
    try:
        db = database.require()
        await db.feedback_predictions.bulk_write(operations, ordered=False)
        cursor = db.feedback_predictions.find(
            {"workspace_id": workspace_id, "feedback_id": {"$in": list(classified_ids)}},
            {"label": 1, "_id": 0},
        )
        counts = {"positive": 0, "neutral": 0, "negative": 0}
        async for prediction in cursor:
            label = prediction.get("label")
            if label in counts:
                counts[label] += 1
    except (PyMongoError, RuntimeError) as exc:
        log.exception("Unable to persist or read sentiment predictions for workspace=%s", workspace_id)
        raise HTTPException(503, _storage_error_detail("Sentiment prediction persistence", exc)) from exc
    summary = dict(analysis.get("summary") or {})
    summary.update({
        "analyzed": sum(counts.values()), "counts": counts,
        "percentages": _rounded_percentages(counts),
        "classification_policy": "Every analyzed record is assigned by the configured classifier's net polarity. Mixed wording is neutral when the net score falls within that engine's neutral range.",
    })
    analysis["summary"] = summary
    return summary


def _analysis_fingerprint(workspace_id: str, records: list[dict[str, Any]], run: dict[str, Any]) -> str:
    dataset = sorted(
        (
            str(item.get("feedback_id") or item.get("id") or ""),
            hashlib.sha256(str(item.get("text") or "").encode("utf-8")).hexdigest(),
            str(item.get("source") or ""), str(item.get("rating") or ""),
            str(item.get("product_id") or ""),
            str(item.get("customer_segment") or ""),
            str(item.get("timestamp") or ""),
        )
        for item in records
    )
    signature = {
        "workspace_id": workspace_id,
        "pipeline_version": run.get("pipeline_version"),
        "sentiment_backend": run.get("sentiment_backend"),
        "sentiment_model": run.get("sentiment_model"),
        "records": dataset,
    }
    return hashlib.sha256(json.dumps(signature, sort_keys=True).encode("utf-8")).hexdigest()


async def _run_analysis(workspace_id: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    latest = await database.require().analysis_runs.find_one(
        {"workspace_id": workspace_id},
        {"dataset_hash": 1, "pipeline_version": 1, "sentiment_backend": 1, "sentiment_model": 1, "result": 1},
        sort=[("created_at", -1)],
    )
    if latest and isinstance(latest.get("result"), dict) \
            and isinstance(latest["result"].get("product_groups"), list) \
            and latest["result"].get("evidence_ids_complete") is True:
        expected = _analysis_fingerprint(workspace_id, records, latest)
        if latest.get("dataset_hash") == expected:
            await _persist_predictions(workspace_id, records, latest["result"])
            return latest["result"]
    result = await _ai_call("/v1/analyze", {"records": records, "include_records": True})
    run = result.get("run", {})
    analysis_id = _analysis_fingerprint(workspace_id, records, run)
    run["run_id"] = analysis_id
    result["run"] = run
    await _persist_predictions(workspace_id, records, result)
    now = datetime.now(timezone.utc)
    try:
        await database.require().analysis_runs.update_one(
            {"workspace_id": workspace_id, "run_id": analysis_id},
            {"$set": {
                "workspace_id": workspace_id, **run, "dataset_hash": analysis_id,
                "summary": result["summary"], "result": result, "created_at": now,
            }},
            upsert=True,
        )
    except (PyMongoError, RuntimeError) as exc:
        log.exception("Unable to persist analysis run for workspace=%s", workspace_id)
        raise HTTPException(503, _storage_error_detail("Analysis persistence", exc)) from exc
    return result


def _workspace_product_context(analysis: dict[str, Any]) -> dict[str, Any]:
    summary = analysis.get("summary") if isinstance(analysis.get("summary"), dict) else {}
    raw_counts = summary.get("counts") if isinstance(summary.get("counts"), dict) else {}
    counts = {label: int(raw_counts.get(label, 0) or 0) for label in ("positive", "neutral", "negative")}
    raw_percentages = summary.get("percentages") if isinstance(summary.get("percentages"), dict) else {}
    total = sum(counts.values())
    percentages = {
        label: float(raw_percentages.get(label, counts[label] * 100 / total if total else 0) or 0)
        for label in counts
    }
    themes = analysis.get("themes") if isinstance(analysis.get("themes"), list) else []
    valid_themes = [theme for theme in themes if isinstance(theme, dict) and theme.get("label")]
    focus_theme = max(
        valid_themes,
        key=lambda theme: (
            float(theme.get("negative_share", 0) or 0) * int(theme.get("count", 0) or 0),
            int(theme.get("count", 0) or 0),
        ),
        default=None,
    )
    run = analysis.get("run") if isinstance(analysis.get("run"), dict) else {}
    return {
        "analysis_id": run.get("run_id"),
        "received": int(summary.get("received", total) or 0),
        "analyzed": int(summary.get("analyzed", total) or 0),
        "counts": counts,
        "percentages": percentages,
        "classification_policy": summary.get("classification_policy", ""),
        "themes": [
            {
                "label": str(theme.get("label")),
                "count": int(theme.get("count", 0) or 0),
                "negative_share": float(theme.get("negative_share", 0) or 0),
                "avg_sentiment": float(theme.get("avg_sentiment", 0) or 0),
                "label_is_auto": bool(theme.get("label_is_auto", False)),
            }
            for theme in valid_themes[:8]
        ],
        "focus_theme": {
            "label": str(focus_theme.get("label")),
            "count": int(focus_theme.get("count", 0) or 0),
            "negative_share": float(focus_theme.get("negative_share", 0) or 0),
            "label_is_auto": bool(focus_theme.get("label_is_auto", False)),
        } if focus_theme else None,
    }


async def _workspace_product_inputs(workspace_id: str, document_name: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    records = await _records(workspace_id)
    if not records:
        raise HTTPException(422, f"Import feedback before generating {document_name}")
    analysis = await _run_analysis(workspace_id, records)
    labels = {
        str(item.get("id")): item.get("label")
        for item in analysis.get("records", [])
        if isinstance(item, dict) and item.get("label") in {"positive", "neutral", "negative"}
    }
    records_by_id = {str(record.get("id")): record for record in records if record.get("id")}
    themes = analysis.get("themes") if isinstance(analysis.get("themes"), list) else []
    context = _workspace_product_context(analysis)
    focus = context.get("focus_theme")
    focus_theme = next(
        (theme for theme in themes if isinstance(theme, dict) and isinstance(focus, dict)
         and theme.get("label") == focus.get("label")),
        None,
    )
    theme_record_ids = focus_theme.get("record_ids", []) if focus_theme else []
    candidate_records = [records_by_id[str(record_id)] for record_id in theme_record_ids if str(record_id) in records_by_id]
    if not candidate_records:
        candidate_records = records

    representative_ids = focus_theme.get("representative_ids", []) if focus_theme else []
    selected_records: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    for record_id in representative_ids:
        record = records_by_id.get(str(record_id))
        if record and record in candidate_records and str(record_id) not in selected_ids:
            selected_records.append(record)
            selected_ids.add(str(record_id))
        if len(selected_records) >= 50:
            break

    label_order = ("negative", "neutral", "positive", "unlabeled")
    candidates_by_sentiment = {
        label: [
            record for record in candidate_records
            if str(record.get("id")) not in selected_ids
            and (labels.get(str(record.get("id"))) or "unlabeled") == label
        ]
        for label in label_order
    }
    selected_counts = {
        label: sum(1 for record in selected_records if (labels.get(str(record.get("id"))) or "unlabeled") == label)
        for label in label_order
    }
    while len(selected_records) < 50 and any(candidates_by_sentiment.values()):
        next_label = max(
            (label for label in label_order if candidates_by_sentiment[label]),
            key=lambda label: (
                (len(candidates_by_sentiment[label]) + selected_counts[label]) / (selected_counts[label] + 1),
                -label_order.index(label),
            ),
        )
        record = candidates_by_sentiment[next_label].pop(0)
        selected_records.append(record)
        selected_ids.add(str(record.get("id")))
        selected_counts[next_label] += 1

    evidence = [
        {
            "id": str(record.get("id") or ""),
            "text": str(record.get("text") or ""),
            "source": str(record.get("source") or "unknown"),
            "sentiment": labels.get(str(record.get("id") or "")),
        }
        for record in selected_records
        if record.get("id") and record.get("text")
    ]
    if not evidence:
        raise HTTPException(422, "Workspace feedback has no usable evidence for product documents")
    context["evidence_selection"] = {
        "method": "theme-representatives-then-sentiment-proportional",
        "focus_theme": focus.get("label") if isinstance(focus, dict) else None,
        "candidate_record_count": len(candidate_records),
        "selected_record_count": len(evidence),
        "sentiment_counts": {
            label: sum(1 for item in evidence if item["sentiment"] == label)
            for label in ("positive", "neutral", "negative")
        },
    }
    return evidence, context


def _workspace_opportunity_summary(context: dict[str, Any]) -> str:
    focus = context.get("focus_theme")
    if isinstance(focus, dict):
        summary = (
            f"Prioritize the candidate workspace theme '{focus['label']}' "
            f"({focus['count']} records; {round(focus['negative_share'] * 100, 1)}% negative)."
        )
        if focus.get("label_is_auto"):
            summary += " The theme label is automatically generated and should be validated against its evidence."
        return summary
    return "Use the workspace sentiment distribution and leading themes to prioritize this product document."


async def _ai_call(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return await AIServiceClient().post(path, payload)
    except AIServiceError as exc:
        raise HTTPException(502, str(exc)) from exc


async def _persist_agent_run(
    workspace_id: str,
    question: str,
    result: dict[str, Any],
    scope: str = "question",
    trigger_question: str | None = None,
) -> str:
    agents = result.get("agents", [])
    failures = sum(isinstance(agent, dict) and agent.get("status") == "failed" for agent in agents)
    lifecycle = "FAILED" if agents and failures == len(agents) else "PARTIAL_COMPLETION" if failures else "COMPLETED"
    persisted_at = datetime.now(timezone.utc)
    run_id = uuid4().hex
    result["lifecycle_status"] = lifecycle
    result["persisted_at"] = persisted_at.isoformat()
    result["scope"] = scope
    result["run_id"] = run_id
    if trigger_question is not None:
        result["trigger_question"] = trigger_question
    try:
        await database.require().agent_runs.insert_one({
            "workspace_id": workspace_id,
            "analysis_id": result.get("analysis_id"),
            "run_id": run_id,
            "question": question,
            "scope": scope,
            "trigger_question": trigger_question,
            "filters": result.get("filters", {}),
            "answer": result.get("answer"),
            "status": lifecycle,
            "persisted_at": persisted_at,
            "agents": agents,
            "result": result,
            "created_at": persisted_at,
        })
    except (PyMongoError, RuntimeError) as exc:
        log.exception("Unable to persist completed Copilot run for workspace=%s", workspace_id)
        raise HTTPException(
            503,
            f"{_storage_error_detail('Agent result persistence', exc)}; synthesis is not complete.",
        ) from exc
    return lifecycle


ANALYSIS_JOB_LEASE_SECONDS = 90
ANALYSIS_JOB_RETENTION_DAYS = 30


async def _append_analysis_job_event(job_id: str, lease_token: str, event: str, data: Any) -> None:
    now = datetime.now(timezone.utc)
    job = await database.require().analysis_jobs.find_one_and_update(
        {"_id": job_id, "lease_token": lease_token},
        {"$inc": {"event_seq": 1}, "$set": {
            "updated_at": now,
            "lease_until": now + timedelta(seconds=ANALYSIS_JOB_LEASE_SECONDS),
        }},
        projection={"event_seq": 1},
        return_document=ReturnDocument.AFTER,
    )
    if not job:
        raise RuntimeError("Analysis job lease was lost")
    await database.require().analysis_job_events.insert_one({
        "job_id": job_id,
        "seq": job["event_seq"],
        "event": event,
        "data": data,
        "created_at": now,
        "expires_at": now + timedelta(days=ANALYSIS_JOB_RETENTION_DAYS),
    })


async def _renew_analysis_job_lease(job_id: str, lease_token: str) -> None:
    while True:
        await asyncio.sleep(20)
        now = datetime.now(timezone.utc)
        result = await database.require().analysis_jobs.update_one(
            {"_id": job_id, "lease_token": lease_token, "status": "processing"},
            {"$set": {"lease_until": now + timedelta(seconds=ANALYSIS_JOB_LEASE_SECONDS), "updated_at": now}},
        )
        if result.matched_count != 1:
            return


async def _process_analysis_job(job: dict[str, Any], lease_token: str) -> None:
    job_id = str(job["_id"])
    request_context_token = request_id_context.set(job.get("request_id") or uuid4().hex)
    heartbeat = asyncio.create_task(_renew_analysis_job_lease(job_id, lease_token))
    try:
        workspace_id = job["workspace_id"]
        scope = job["scope"]
        user = {"_id": job["user_id"], "role": job.get("user_role", "user")}
        await _workspace(workspace_id, user, "ai.use")
        request = job.get("request", {})
        records = await _filtered_feedback_records(
            workspace_id, await _records(workspace_id, _feedback_limit(user)), request.get("filters"),
        )
        if scope == "workspace" and not records:
            raise HTTPException(422, "No feedback matches the selected filters")
        if scope == "question" and not records:
            raise HTTPException(422, "No feedback matches the selected filters")
        analysis = await _run_analysis(workspace_id, records) if records else None
        question = request.get("question") if scope == "question" else (
            "Analyze the workspace feedback for recurring customer needs, sentiment, product opportunities, and delivery risks."
        )
        request_payload = {
            "question": question,
            "top_k": 20 if scope == "workspace" else request.get("top_k", 8),
            "use_llm": request.get("use_llm", True),
            "records": records,
            "user_role": user.get("role", "user"),
            "analysis_id": analysis.get("run", {}).get("run_id") if analysis else None,
            "workspace_analytics": analysis.get("summary") if analysis else None,
            "response_language": request.get("response_language", "en"),
        }
        if scope == "question":
            request_payload["rice_inputs"] = request.get("rice_inputs", [])

        await _append_analysis_job_event(job_id, lease_token, "lifecycle", {"status": "PROCESSING"})
        completed = False
        async for event in AIServiceClient().stream("/v1/multi-agent/query/stream", request_payload):
            name, data = event.get("event"), event.get("data")
            if name == "error":
                detail = data.get("detail") if isinstance(data, dict) else None
                raise AIServiceError(detail if isinstance(detail, str) else "AI agent analysis failed")
            if name == "completed":
                if not isinstance(data, dict):
                    raise AIServiceError("AI service returned an invalid completed response")
                result = data
                result["workspace_analytics"] = analysis.get("summary") if analysis else None
                result["filters"] = _workspace_filter_values(request.get("filters"))
                trigger_question = job.get("trigger_question") if scope == "workspace" else None
                lifecycle = await _persist_agent_run(
                    workspace_id,
                    "Workspace-wide agent analysis" if scope == "workspace" else str(question),
                    result,
                    scope=scope,
                    trigger_question=trigger_question,
                )
                now = datetime.now(timezone.utc)
                await database.require().analysis_jobs.update_one(
                    {"_id": job_id, "lease_token": lease_token},
                    {"$set": {"result": result, "run_id": result["run_id"], "updated_at": now}},
                )
                await _append_analysis_job_event(job_id, lease_token, "lifecycle", {"status": lifecycle})
                await _append_analysis_job_event(
                    job_id,
                    lease_token,
                    "completed",
                    {"run_id": result["run_id"], "lifecycle_status": lifecycle},
                )
                await database.require().analysis_jobs.update_one(
                    {"_id": job_id, "lease_token": lease_token},
                    {"$set": {
                        "status": "completed",
                        "completed_at": now,
                        "updated_at": now,
                        "expires_at": now + timedelta(days=ANALYSIS_JOB_RETENTION_DAYS),
                    }, "$unset": {"request": "", "lease_token": "", "lease_until": ""}},
                )
                completed = True
                break
            await _append_analysis_job_event(job_id, lease_token, str(name or "message"), data)
        if not completed:
            raise AIServiceError("AI service closed without a completed response")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.exception("Analysis job failed job_id=%s exception_type=%s", job_id, type(exc).__name__)
        if isinstance(exc, HTTPException):
            detail = str(exc.detail)
        elif isinstance(exc, AIServiceError):
            detail = str(exc)
        else:
            detail = "Unable to complete analysis. Please retry."
        detail = detail[:1000]
        now = datetime.now(timezone.utc)
        try:
            await _append_analysis_job_event(job_id, lease_token, "error", {"detail": detail})
            await database.require().analysis_jobs.update_one(
                {"_id": job_id, "lease_token": lease_token},
                {"$set": {
                    "status": "failed",
                    "error": detail,
                    "completed_at": now,
                    "updated_at": now,
                    "expires_at": now + timedelta(days=ANALYSIS_JOB_RETENTION_DAYS),
                }, "$unset": {"request": "", "lease_token": "", "lease_until": ""}},
            )
        except Exception:
            log.exception("Unable to persist analysis job failure job_id=%s", job_id)
    finally:
        heartbeat.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat
        request_id_context.reset(request_context_token)


async def _analysis_job_worker() -> None:
    worker_id = uuid4().hex
    while True:
        try:
            now = datetime.now(timezone.utc)
            lease_token = f"{worker_id}:{uuid4().hex}"
            job = await database.require().analysis_jobs.find_one_and_update(
                {"$or": [
                    {"status": "queued"},
                    {"status": "processing", "lease_until": {"$lte": now}},
                ]},
                {"$set": {
                    "status": "processing",
                    "lease_token": lease_token,
                    "lease_until": now + timedelta(seconds=ANALYSIS_JOB_LEASE_SECONDS),
                    "updated_at": now,
                }, "$inc": {"attempts": 1}},
                sort=[("created_at", 1)],
                return_document=ReturnDocument.AFTER,
            )
            if not job:
                await asyncio.sleep(1)
                continue
            if job.get("attempts", 1) > 3:
                detail = "Analysis could not be recovered after repeated worker interruptions."
                await _append_analysis_job_event(str(job["_id"]), lease_token, "error", {"detail": detail})
                now = datetime.now(timezone.utc)
                await database.require().analysis_jobs.update_one(
                    {"_id": job["_id"], "lease_token": lease_token},
                    {"$set": {
                        "status": "failed",
                        "error": detail,
                        "completed_at": now,
                        "updated_at": now,
                        "expires_at": now + timedelta(days=ANALYSIS_JOB_RETENTION_DAYS),
                    }, "$unset": {"request": "", "lease_token": "", "lease_until": ""}},
                )
                continue
            await _process_analysis_job(job, lease_token)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Analysis job worker loop encountered an error")
            await asyncio.sleep(1)


async def _enqueue_analysis_job(
    workspace_id: str,
    user: dict[str, Any],
    scope: str,
    request: dict[str, Any],
) -> str:
    workspace = await database.require().workspaces.find_one(
        {"_id": ObjectId(workspace_id)}, {"data_purge_lock": 1},
    )
    if not workspace:
        raise HTTPException(404, "Workspace not found")
    if workspace.get("data_purge_lock"):
        raise HTTPException(409, "Workspace data deletion is in progress")
    job_id = uuid4().hex
    now = datetime.now(timezone.utc)
    question = request.get("question", "")
    await database.require().analysis_jobs.insert_one({
        "_id": job_id,
        "workspace_id": workspace_id,
        "user_id": user["_id"],
        "user_role": user.get("role", "user"),
        "scope": scope,
        "question": question if scope == "question" else "Workspace-wide agent analysis",
        "trigger_question": request.get("trigger_question") if scope == "workspace" else None,
        "request": request,
        "request_id": request_id_context.get(),
        "status": "queued",
        "attempts": 0,
        "event_seq": 0,
        "created_at": now,
        "updated_at": now,
    })
    log.info("analysis job queued job_id=%s scope=%s", job_id, scope)
    return job_id


async def _analysis_job_event_stream(
    workspace_id: str,
    job_id: str,
    request: Request,
    after: int = 0,
    include_job_event: bool = False,
):
    if include_job_event:
        job = await database.require().analysis_jobs.find_one(
            {"_id": job_id, "workspace_id": workspace_id},
            {"status": 1, "scope": 1},
        )
        if not job:
            yield 'event: error\ndata: {"detail":"Analysis job not found."}\n\n'
            return
        yield f"event: job\ndata: {json.dumps({'job_id': job_id, 'status': job.get('status')})}\n\n"
    sequence = max(0, after)
    last_keepalive = perf_counter()
    while True:
        cursor = database.require().analysis_job_events.find({
            "job_id": job_id,
            "seq": {"$gt": sequence},
        }).sort("seq", 1).limit(50)
        events = [event async for event in cursor]
        if events:
            for item in events:
                sequence = int(item["seq"])
                event_name = str(item.get("event", "message"))
                event_data = item.get("data")
                if event_name == "completed":
                    job = await database.require().analysis_jobs.find_one(
                        {"_id": job_id, "workspace_id": workspace_id},
                        {"result": 1},
                    )
                    event_data = job.get("result") if job else None
                yield f"id: {sequence}\nevent: {event_name}\ndata: {json.dumps(event_data, ensure_ascii=False)}\n\n"
                if event_name in {"completed", "error"}:
                    return
            continue
        job = await database.require().analysis_jobs.find_one(
            {"_id": job_id, "workspace_id": workspace_id},
            {"status": 1, "error": 1, "result": 1},
        )
        if not job:
            yield 'event: error\ndata: {"detail":"Analysis job not found."}\n\n'
            return
        if job.get("status") == "completed":
            yield f"event: completed\ndata: {json.dumps(job.get('result'), ensure_ascii=False)}\n\n"
            return
        if job.get("status") == "failed":
            yield f"event: error\ndata: {json.dumps({'detail': job.get('error', 'Analysis failed.')})}\n\n"
            return
        if await request.is_disconnected():
            return
        if perf_counter() - last_keepalive >= 15:
            yield ": keepalive\n\n"
            last_keepalive = perf_counter()
        await asyncio.sleep(0.5)


@app.get("/api/workspaces/{workspace_id}/feedback")
async def list_feedback(workspace_id: str, limit: int = 200, ids: list[str] | None = Query(default=None),
                        user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.read")
    if limit < 1 or limit > 1000:
        raise HTTPException(422, "limit must be between 1 and 1000")
    limit = min(limit, _feedback_limit(user))
    if ids:
        if len(ids) > 100:
            raise HTTPException(422, "ids may contain at most 100 records")
        cursor = database.require().feedback.find({"workspace_id": workspace_id, "id": {"$in": ids}}).limit(limit)
        return [_record(item) async for item in cursor]
    return await _records(workspace_id, limit)


@app.get("/api/workspaces/{workspace_id}/artifacts")
async def list_artifacts(workspace_id: str, artifact_type: str | None = None, limit: int = 50,
                         user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.read")
    if limit < 1 or limit > 200:
        raise HTTPException(422, "limit must be between 1 and 200")
    query: dict[str, Any] = {"workspace_id": workspace_id}
    if artifact_type:
        query["type"] = artifact_type
    cursor = database.require().artifacts.find(query).sort("created_at", -1).limit(limit)
    return [{"id": str(item["_id"]), "type": item.get("type"), "title": item.get("title"),
             "content": item.get("content"), "created_at": item.get("created_at"),
             "updated_at": item.get("updated_at", item.get("created_at")),
             "version": item.get("version", 1)} async for item in cursor]


@app.get("/api/workspaces/{workspace_id}/artifacts/{artifact_id}")
async def get_artifact(workspace_id: str, artifact_id: str, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.read")
    if not ObjectId.is_valid(artifact_id):
        raise HTTPException(404, "Artifact not found")
    item = await database.require().artifacts.find_one({"_id": ObjectId(artifact_id), "workspace_id": workspace_id})
    if not item:
        raise HTTPException(404, "Artifact not found")
    return {"id": artifact_id, "type": item.get("type"), "title": item.get("title"),
            "content": item.get("content"), "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at", item.get("created_at")),
            "version": item.get("version", 1)}


def _validate_artifact_content(artifact_type: str, content: dict[str, Any]) -> None:
    if artifact_type == "prd":
        document = content.get("prd")
        if not isinstance(document, dict):
            raise HTTPException(422, "PRD content must include a prd object")
        for field in ("title", "problem", "proposed_solution"):
            if not isinstance(document.get(field), str) or len(document[field]) > 20000:
                raise HTTPException(422, f"PRD {field} must be text no longer than 20000 characters")
        for field in ("goals", "requirements", "acceptance_criteria", "success_metrics", "risks", "open_questions"):
            values = document.get(field, [])
            if not isinstance(values, list) or len(values) > 100 or any(
                not isinstance(value, str) or len(value) > 4000 for value in values
            ):
                raise HTTPException(422, f"PRD {field} must be a list of at most 100 text items")
        evidence = document.get("evidence", [])
        if not isinstance(evidence, list):
            raise HTTPException(422, "PRD evidence must be a list")
        return
    if artifact_type == "user-stories":
        stories = content.get("stories")
        if not isinstance(stories, list) or not stories or len(stories) > 100:
            raise HTTPException(422, "User story content must include between 1 and 100 stories")
        for story in stories:
            if not isinstance(story, dict):
                raise HTTPException(422, "Each user story must be an object")
            for field in ("title", "story", "user_role", "business_value"):
                value = story.get(field, "")
                max_length = 500 if field == "title" else 20000
                if not isinstance(value, str) or len(value) > max_length:
                    raise HTTPException(422, f"User story {field} must be text no longer than {max_length} characters")
                if field in {"title", "story"} and not value.strip():
                    raise HTTPException(422, f"User story {field} cannot be empty")
            if story.get("priority", "medium") not in {"high", "medium", "low", "unranked"}:
                raise HTTPException(422, "User story priority must be high, medium, low, or unranked")
            criteria = story.get("acceptance_criteria", [])
            evidence_ids = story.get("evidence_ids", [])
            if not isinstance(criteria, list) or len(criteria) > 100 or any(
                not isinstance(value, str) or len(value) > 4000 for value in criteria
            ):
                raise HTTPException(422, "Acceptance criteria must be a list of at most 100 text items")
            if not isinstance(evidence_ids, list) or any(not isinstance(value, str) for value in evidence_ids):
                raise HTTPException(422, "User story evidence_ids must be a list of text IDs")
        return
    if artifact_type == "roadmap-plan":
        items = content.get("items")
        if not isinstance(items, list) or not items or len(items) > 200:
            raise HTTPException(422, "Roadmap content must include between 1 and 200 items")
        allowed_statuses = {"backlog", "planned", "in_progress", "done", "blocked"}
        for item in items:
            if not isinstance(item, dict):
                raise HTTPException(422, "Each roadmap item must be an object")
            for field, max_length in (("id", 128), ("title", 300), ("horizon", 80), ("milestone", 2000),
                                      ("rationale", 4000), ("owner", 120), ("target_date", 32),
                                      ("success_metric", 500), ("baseline_metric", 500), ("actual_result", 500),
                                      ("jira_url", 500)):
                value = item.get(field, "")
                if field == "target_date" and value is None:
                    continue
                if not isinstance(value, str) or len(value) > max_length:
                    raise HTTPException(422, f"Roadmap {field} must be text no longer than {max_length} characters")
            status = item.get("status", "planned")
            if not item["title"].strip() or not isinstance(status, str) or status not in allowed_statuses:
                raise HTTPException(422, "Roadmap items need a title and a valid execution status")
            outcome_status = item.get("outcome_status", "not_measured")
            if not isinstance(outcome_status, str) or outcome_status not in {"not_measured", "in_progress", "achieved", "missed"}:
                raise HTTPException(422, "Roadmap outcome_status must be not_measured, in_progress, achieved, or missed")
            evidence_ids = item.get("evidence_ids", [])
            dependencies = item.get("dependencies", [])
            if not isinstance(evidence_ids, list) or len(evidence_ids) > 1000 or any(not isinstance(value, str) for value in evidence_ids):
                raise HTTPException(422, "Roadmap evidence_ids must be a list of at most 1000 text IDs")
            if not isinstance(dependencies, list) or len(dependencies) > 200 or any(not isinstance(value, str) for value in dependencies):
                raise HTTPException(422, "Roadmap dependencies must be a list of at most 200 text IDs")
        return
    raise HTTPException(422, "This artifact type cannot be edited")


async def _update_product_artifact(
    workspace_id: str,
    artifact_id: str,
    user: dict[str, Any],
    title: str,
    content: dict[str, Any],
    expected_version: int,
) -> dict[str, Any]:
    if not ObjectId.is_valid(artifact_id):
        raise HTTPException(404, "Artifact not found")
    artifact_key = ObjectId(artifact_id)
    collection = database.require().artifacts
    item = await collection.find_one({"_id": artifact_key, "workspace_id": workspace_id})
    if not item:
        raise HTTPException(404, "Artifact not found")
    artifact_type = item.get("type")
    permission = "prd.generate" if artifact_type == "prd" else "stories.generate" if artifact_type == "user-stories" else "ai.use" if artifact_type == "roadmap-plan" else None
    if permission is None:
        raise HTTPException(422, "This artifact type cannot be edited")
    await _workspace(workspace_id, user, permission)
    title = title.strip()
    if len(title) < 3 or len(title) > 200:
        raise HTTPException(422, "Document title must be between 3 and 200 characters")
    current_version = item.get("version", 1)
    if current_version != expected_version:
        raise HTTPException(409, "This document changed since it was opened. Reload it before saving.")
    _validate_artifact_content(artifact_type, content)

    previous_content = item.get("content", {})
    previous_metadata = previous_content if isinstance(previous_content, dict) else {}
    updated_content = dict(previous_metadata)

    if artifact_type == "prd":
        updated_prd = dict(content["prd"])
        previous_prd = previous_metadata.get("prd", {})
        updated_prd["title"] = title
        if isinstance(previous_prd, dict) and "evidence" in previous_prd:
            updated_prd["evidence"] = previous_prd["evidence"]
        updated_content["prd"] = updated_prd
    elif artifact_type == "user-stories":
        evidence_by_id: dict[str, list[str]] = {}
        historical_contents = [previous_metadata] + [
            version.get("content", {})
            for version in item.get("versions", [])
            if isinstance(version, dict)
        ]
        for historical_content in historical_contents:
            historical_stories = historical_content.get("stories", []) if isinstance(historical_content, dict) else []
            if isinstance(historical_stories, list):
                evidence_by_id.update({
                    story["id"]: story.get("evidence_ids", [])
                    for story in historical_stories
                    if isinstance(story, dict) and isinstance(story.get("id"), str)
                })
        updated_content["stories"] = [
            {**story, "evidence_ids": evidence_by_id.get(story.get("id"), [])}
            for story in content["stories"]
        ]
    else:
        previous_items = previous_metadata.get("items", [])
        evidence_by_id = {
            entry["id"]: entry.get("evidence_ids", [])
            for entry in previous_items
            if isinstance(entry, dict) and isinstance(entry.get("id"), str)
        } if isinstance(previous_items, list) else {}
        updated_content["items"] = [
            {**roadmap_item, "evidence_ids": evidence_by_id.get(roadmap_item.get("id"), roadmap_item.get("evidence_ids", []))}
            for roadmap_item in content["items"]
        ]

    now = datetime.now(timezone.utc)
    if artifact_type == "roadmap-plan":
        metadata = updated_content.get("artifact", {})
        metadata = dict(metadata) if isinstance(metadata, dict) else {}
        metadata.update({"id": artifact_id, "type": artifact_type, "title": title,
                        "version": current_version + 1, "updated_at": now})
        updated_content["artifact"] = metadata
    history_entry = {
        "version": current_version,
        "title": item.get("title", ""),
        "content": previous_content,
        "created_at": item.get("updated_at", item.get("created_at", now)),
        "created_by": item.get("updated_by"),
    }
    query: dict[str, Any] = {"_id": artifact_key, "workspace_id": workspace_id}
    if "version" in item:
        query["version"] = current_version
    else:
        query["version"] = {"$exists": False}
    result = await collection.update_one(query, {
        "$set": {
            "title": title,
            "content": updated_content,
            "version": current_version + 1,
            "updated_at": now,
            "updated_by": user["_id"],
        },
        "$push": {"versions": history_entry},
    })
    if result.matched_count != 1:
        raise HTTPException(409, "This document changed since it was opened. Reload it before saving.")
    return {
        "id": artifact_id,
        "type": artifact_type,
        "title": title,
        "content": updated_content,
        "created_at": item.get("created_at"),
        "updated_at": now,
        "version": current_version + 1,
    }


@app.put("/api/workspaces/{workspace_id}/artifacts/{artifact_id}")
async def update_product_artifact(
    workspace_id: str,
    artifact_id: str,
    payload: ArtifactUpdatePayload,
    user: dict = Depends(current_user),
):
    return await _update_product_artifact(
        workspace_id, artifact_id, user, payload.title.strip(), payload.content, payload.expected_version,
    )


@app.get("/api/workspaces/{workspace_id}/artifacts/{artifact_id}/versions")
async def list_artifact_versions(
    workspace_id: str,
    artifact_id: str,
    user: dict = Depends(current_user),
):
    if not ObjectId.is_valid(artifact_id):
        raise HTTPException(404, "Artifact not found")
    item = await database.require().artifacts.find_one(
        {"_id": ObjectId(artifact_id), "workspace_id": workspace_id},
        {"type": 1, "versions": 1},
    )
    if not item:
        raise HTTPException(404, "Artifact not found")
    permission = "prd.generate" if item.get("type") == "prd" else "stories.generate" if item.get("type") == "user-stories" else "ai.use" if item.get("type") == "roadmap-plan" else None
    if permission is None:
        raise HTTPException(422, "This artifact type does not have editable versions")
    await _workspace(workspace_id, user, permission)
    return [{
        "version": version.get("version"),
        "title": version.get("title"),
        "created_at": version.get("created_at"),
    } for version in reversed(item.get("versions", [])) if isinstance(version, dict)]


@app.post("/api/workspaces/{workspace_id}/artifacts/{artifact_id}/versions/{version}/restore")
async def restore_artifact_version(
    workspace_id: str,
    artifact_id: str,
    version: int,
    payload: ArtifactRestorePayload,
    user: dict = Depends(current_user),
):
    if not ObjectId.is_valid(artifact_id):
        raise HTTPException(404, "Artifact not found")
    item = await database.require().artifacts.find_one({"_id": ObjectId(artifact_id), "workspace_id": workspace_id})
    if not item:
        raise HTTPException(404, "Artifact not found")
    previous = next(
        (entry for entry in item.get("versions", []) if isinstance(entry, dict) and entry.get("version") == version),
        None,
    )
    if previous is None:
        raise HTTPException(404, "Artifact version not found")
    return await _update_product_artifact(
        workspace_id, artifact_id, user, previous.get("title", ""), previous.get("content", {}),
        payload.expected_version,
    )


@app.get("/api/workspaces/{workspace_id}/analysis-runs")
async def list_analysis_runs(workspace_id: str, limit: int = 20, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.read")
    if limit < 1 or limit > 100:
        raise HTTPException(422, "limit must be between 1 and 100")
    cursor = database.require().analysis_runs.find({"workspace_id": workspace_id}).sort("created_at", -1).limit(limit)
    return [{"id": str(item["_id"]), "run_id": item.get("run_id"), "status": item.get("status", "completed"),
             "summary": item.get("summary"), "created_at": item.get("created_at")} async for item in cursor]


@app.get("/api/workspaces/{workspace_id}/analysis-jobs")
async def list_analysis_jobs(
    workspace_id: str,
    scope: str = "question",
    limit: int = 10,
    user: dict = Depends(current_user),
):
    await _workspace(workspace_id, user, "ai.use")
    if scope not in {"question", "workspace"}:
        raise HTTPException(422, "scope must be question or workspace")
    if limit < 1 or limit > 50:
        raise HTTPException(422, "limit must be between 1 and 50")
    cursor = database.require().analysis_jobs.find(
        {"workspace_id": workspace_id, "scope": scope},
        {"status": 1, "question": 1, "trigger_question": 1, "error": 1, "run_id": 1,
         "attempts": 1, "created_at": 1, "updated_at": 1, "completed_at": 1},
    ).sort("created_at", -1).limit(limit)
    return [{
        "id": str(item["_id"]),
        "scope": item.get("scope", scope),
        "status": item.get("status", "queued"),
        "question": item.get("question", ""),
        "trigger_question": item.get("trigger_question"),
        "error": item.get("error"),
        "run_id": item.get("run_id"),
        "attempts": item.get("attempts", 0),
        "created_at": item.get("created_at"),
        "updated_at": item.get("updated_at"),
        "completed_at": item.get("completed_at"),
    } async for item in cursor]


@app.get("/api/workspaces/{workspace_id}/analysis-jobs/{job_id}/events")
async def stream_analysis_job_events(
    workspace_id: str,
    job_id: str,
    request: Request,
    after: int = Query(default=0, ge=0),
    user: dict = Depends(current_user),
):
    await _workspace(workspace_id, user, "ai.use")
    if not await database.require().analysis_jobs.find_one({"_id": job_id, "workspace_id": workspace_id}, {"_id": 1}):
        raise HTTPException(404, "Analysis job not found")
    return StreamingResponse(
        _analysis_job_event_stream(workspace_id, job_id, request, after),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/workspaces/{workspace_id}/agent-runs")
async def list_agent_runs(workspace_id: str, limit: int = 20, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.read")
    if limit < 1 or limit > 100:
        raise HTTPException(422, "limit must be between 1 and 100")
    cursor = database.require().agent_runs.find(
        {"workspace_id": workspace_id, "scope": {"$ne": "workspace"}},
        {"question": 1, "scope": 1, "trigger_question": 1, "status": 1, "created_at": 1, "result": 1},
    ).sort("created_at", -1).limit(limit)
    return [{
        "id": str(item["_id"]),
        "question": item.get("question", ""),
        "scope": item.get("scope", "question"),
        "trigger_question": item.get("trigger_question"),
        "status": item.get("status", "COMPLETED"),
        "created_at": item.get("created_at"),
        "filters": item.get("filters", item.get("result", {}).get("filters", {})),
        "result": item.get("result", {}),
    } async for item in cursor]


@app.get("/api/workspaces/{workspace_id}/workspace-agent-runs")
async def list_workspace_agent_runs(workspace_id: str, limit: int = 5, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "feedback.read")
    if limit < 1 or limit > 20:
        raise HTTPException(422, "limit must be between 1 and 20")
    cursor = database.require().agent_runs.find(
        {"workspace_id": workspace_id, "scope": "workspace"},
        {"question": 1, "scope": 1, "trigger_question": 1, "status": 1, "created_at": 1, "result": 1},
    ).sort("created_at", -1).limit(limit)
    return [{
        "id": str(item["_id"]),
        "question": item.get("question", "Workspace feedback analysis"),
        "scope": "workspace",
        "trigger_question": item.get("trigger_question"),
        "status": item.get("status", "COMPLETED"),
        "created_at": item.get("created_at"),
        "filters": item.get("filters", item.get("result", {}).get("filters", {})),
        "result": item.get("result", {}),
    } async for item in cursor]


@app.get("/api/workspaces/{workspace_id}/overview")
async def overview(
    workspace_id: str,
    product_id: str | None = None,
    source: str | None = None,
    sentiment: Literal["positive", "neutral", "negative"] | None = None,
    customer_segment: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    user: dict = Depends(current_user),
):
    await _workspace(workspace_id, user, "feedback.read")
    records = await _records(workspace_id)
    filters = WorkspaceFiltersPayload(
        product_id=product_id, source=source, sentiment=sentiment,
        customer_segment=customer_segment, date_from=date_from, date_to=date_to,
    )
    filter_values = _workspace_filter_values(filters)
    selected = await _filtered_feedback_records(workspace_id, records, filters)
    if not selected:
        return _empty_filtered_overview(filter_values)
    analysis = await _run_analysis(workspace_id, selected)
    analysis["filters"] = filter_values
    return analysis


@app.post("/api/workspaces/{workspace_id}/quality-evaluation")
async def evaluate_workspace_quality(
    workspace_id: str,
    payload: QualityEvaluationPayload,
    admin: dict = Depends(require_admin),
):
    await _workspace(workspace_id, admin)
    identities: dict[str, dict[str, Any]] = {}
    workspace_records = await _records(workspace_id)
    for record in workspace_records:
        if record.get("id"):
            identities[str(record["id"])] = record
        if record.get("feedback_id"):
            identities[str(record["feedback_id"])] = record

    annotations: dict[str, Any] = {}
    selected_records: list[dict[str, Any]] = []
    for annotation in payload.records:
        if annotation.feedback_id in annotations:
            raise HTTPException(422, f"Duplicate feedback_id in evaluation: {annotation.feedback_id}")
        record = identities.get(annotation.feedback_id)
        if record is None:
            raise HTTPException(422, f"Feedback record not found in this workspace: {annotation.feedback_id}")
        canonical_id = str(record["id"])
        annotations[canonical_id] = annotation
        selected_records.append(record)

    analysis = await _run_analysis(workspace_id, selected_records)
    predictions = {
        str(record.get("id")): record for record in analysis.get("records", [])
        if isinstance(record, dict) and record.get("id") is not None
    }
    labels = ("positive", "neutral", "negative")
    confusion = {actual: {predicted: 0 for predicted in labels} for actual in labels}
    theme_total = theme_matches = 0
    aspect_gold: set[tuple[str, str]] = set()
    for record_id, annotation in annotations.items():
        predicted = predictions.get(record_id, {})
        predicted_sentiment = predicted.get("label")
        if predicted_sentiment in labels:
            confusion[annotation.expected_sentiment][predicted_sentiment] += 1
        if annotation.expected_theme:
            theme_total += 1
            theme_matches += int(str(predicted.get("theme", "")).strip().casefold() == annotation.expected_theme.strip().casefold())
        aspect_gold.update((record_id, aspect.strip().casefold()) for aspect in annotation.expected_aspects if aspect.strip())

    aspect_predicted: set[tuple[str, str]] = set()
    references: list[str] = []
    for section in ("themes", "aspects", "insights"):
        for item in analysis.get(section, []):
            if isinstance(item, dict):
                references.extend(str(value) for value in item.get("record_ids", item.get("evidence_ids", [])) if value is not None)
    id_to_canonical = {
        identity: str(record["id"])
        for identity, record in identities.items()
        if str(record.get("id", "")) in annotations
    }
    for aspect in analysis.get("aspects", []):
        if not isinstance(aspect, dict):
            continue
        aspect_name = str(aspect.get("aspect", "")).strip().casefold()
        for evidence_id in aspect.get("evidence_ids", []):
            canonical_id = id_to_canonical.get(str(evidence_id))
            if canonical_id and aspect_name:
                aspect_predicted.add((canonical_id, aspect_name))

    def metric_scores(matrix: dict[str, dict[str, int]]) -> tuple[float, float]:
        correct = sum(matrix[label][label] for label in labels)
        total = sum(sum(matrix[label].values()) for label in labels)
        f1_values = []
        for label in labels:
            true_positive = matrix[label][label]
            false_positive = sum(matrix[actual][label] for actual in labels if actual != label)
            false_negative = sum(matrix[label][predicted] for predicted in labels if predicted != label)
            denominator = 2 * true_positive + false_positive + false_negative
            f1_values.append(2 * true_positive / denominator if denominator else 0.0)
        return (correct / total if total else 0.0, sum(f1_values) / len(f1_values))

    sentiment_accuracy, macro_f1 = metric_scores(confusion)
    aspect_true_positive = len(aspect_gold & aspect_predicted)
    aspect_precision_denominator = len(aspect_predicted)
    aspect_recall_denominator = len(aspect_gold)
    aspect_f1 = None
    if aspect_precision_denominator or aspect_recall_denominator:
        aspect_denominator = 2 * aspect_true_positive + (aspect_precision_denominator - aspect_true_positive) + (aspect_recall_denominator - aspect_true_positive)
        aspect_f1 = 2 * aspect_true_positive / aspect_denominator if aspect_denominator else 0.0
    valid_identities = set(identities)
    integrity = sum(reference in valid_identities for reference in references)
    return {
        "evaluated_records": len(annotations),
        "sentiment_accuracy": round(sentiment_accuracy, 4),
        "sentiment_macro_f1": round(macro_f1, 4),
        "sentiment_confusion": confusion,
        "theme_agreement": round(theme_matches / theme_total, 4) if theme_total else None,
        "theme_labeled_records": theme_total,
        "aspect_f1": round(aspect_f1, 4) if aspect_f1 is not None else None,
        "aspect_gold_count": len(aspect_gold),
        "aspect_predicted_count": len(aspect_predicted),
        "evidence_id_integrity": round(integrity / len(references), 4) if references else None,
        "evidence_references_checked": len(references),
        "invalid_evidence_references": len(references) - integrity,
        "limitations": [
            "Metrics compare predictions with administrator-reviewed labels for this sample; they are not population-wide guarantees.",
            "Theme agreement is exact normalized label agreement, not semantic clustering quality.",
            "Evidence ID integrity checks whether cited IDs exist; it does not assess whether citations support the generated claim.",
        ],
    }


@app.post("/api/workspaces/{workspace_id}/opportunities/score")
async def score_opportunities(workspace_id: str, payload: dict[str, Any], user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "prioritization.use")
    filters = _workspace_filter_values(payload.get("filters"))
    scoring_payload = {key: value for key, value in payload.items() if key != "filters"}
    result = await _ai_call("/v1/opportunities/score", scoring_payload)
    await database.require().prioritization_runs.insert_one({
        "workspace_id": workspace_id, "request": scoring_payload, "filters": filters, "result": result,
        "created_at": datetime.now(timezone.utc),
    })
    return result


@app.get("/api/workspaces/{workspace_id}/prioritization-runs")
async def list_prioritization_runs(workspace_id: str, limit: int = 20, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "prioritization.use")
    if limit < 1 or limit > 100:
        raise HTTPException(422, "limit must be between 1 and 100")
    cursor = database.require().prioritization_runs.find({"workspace_id": workspace_id}).sort("created_at", -1).limit(limit)
    return [{"id": str(item["_id"]), "request": item.get("request", {}),
             "result": item.get("result"), "filters": item.get("filters", {}),
             "created_at": item.get("created_at")}
            async for item in cursor]


@app.post("/api/workspaces/{workspace_id}/artifacts/prd")
async def generate_prd(workspace_id: str, payload: PRDPayload, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "prd.generate")
    evidence, workspace_context = await _workspace_product_inputs(workspace_id, "a PRD")
    result = await _ai_call("/v1/prd", {
        "title": payload.title,
        "opportunity_summary": payload.opportunity_summary or _workspace_opportunity_summary(workspace_context),
        "constraints": payload.constraints,
        "use_llm": payload.use_llm,
        "workspace_context": workspace_context,
        "evidence": evidence,
    })
    result["workspace_context"] = workspace_context
    artifact_id = ObjectId()
    created_at = datetime.now(timezone.utc)
    await database.require().artifacts.insert_one({
        "_id": artifact_id,
        "workspace_id": workspace_id,
        "type": "prd",
        "title": payload.title,
        "content": result,
        "version": 1,
        "versions": [],
        "created_at": created_at,
    })
    result["artifact"] = {
        "id": str(artifact_id), "type": "prd", "title": payload.title,
        "version": 1, "created_at": created_at, "updated_at": created_at,
    }
    return result


@app.post("/api/workspaces/{workspace_id}/artifacts/user-stories")
async def generate_user_stories(workspace_id: str, payload: UserStoryPayload, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "stories.generate")
    evidence, workspace_context = await _workspace_product_inputs(workspace_id, "user stories")
    result = await _ai_call("/v1/user-stories", {
        "title": payload.title,
        "problem": payload.problem or _workspace_opportunity_summary(workspace_context),
        "constraints": payload.constraints,
        "use_llm": payload.use_llm,
        "workspace_context": workspace_context,
        "evidence": evidence,
    })
    result["workspace_context"] = workspace_context
    artifact_id = ObjectId()
    created_at = datetime.now(timezone.utc)
    await database.require().artifacts.insert_one({
        "_id": artifact_id,
        "workspace_id": workspace_id,
        "type": "user-stories",
        "title": payload.title,
        "content": result,
        "version": 1,
        "versions": [],
        "created_at": created_at,
    })
    result["artifact"] = {
        "id": str(artifact_id), "type": "user-stories", "title": payload.title,
        "version": 1, "created_at": created_at, "updated_at": created_at,
    }
    return result


@app.post("/api/workspaces/{workspace_id}/roadmap/plan")
async def roadmap_plan(workspace_id: str, payload: RoadmapPayload, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "ai.use")
    filters = _workspace_filter_values(payload.filters)
    records = await _filtered_feedback_records(workspace_id, await _records(workspace_id), payload.filters)
    if not records:
        raise HTTPException(422, "No feedback matches the selected roadmap filters")
    analysis = await _run_analysis(workspace_id, records)
    themes = analysis.get("themes", [])
    score_query: dict[str, Any] = {"workspace_id": workspace_id, "filters": filters}
    if not filters:
        score_query = {"workspace_id": workspace_id, "$or": [{"filters": {}}, {"filters": {"$exists": False}}]}
    latest_score_run = await database.require().prioritization_runs.find_one(
        score_query,
        {"result.ranked": 1},
        sort=[("created_at", -1)],
    )
    ranked = latest_score_run.get("result", {}).get("ranked", []) if latest_score_run else []
    scores_by_title = {
        str(item.get("title", "")).casefold(): item
        for item in ranked if isinstance(item, dict) and item.get("title")
    }
    opportunities = [{
        "id": item.get("theme_id", f"theme-{index + 1}"),
        "title": item.get("label", "Untitled theme"),
        "score": float(scores_by_title.get(str(item.get("label", "")).casefold(), {}).get("score", 0)),
        "evidence_count": int(item.get("count", 0)),
        "evidence_ids": item.get("record_ids", []),
        "dependencies": scores_by_title.get(str(item.get("label", "")).casefold(), {}).get("dependencies", []),
        "input_sources": scores_by_title.get(str(item.get("label", "")).casefold(), {}).get("input_sources", {}),
        "validation_status": scores_by_title.get(str(item.get("label", "")).casefold(), {}).get("validation_status", "provisional"),
    } for index, item in enumerate(themes) if isinstance(item, dict)]
    if not opportunities:
        raise HTTPException(422, "The analysis did not produce roadmap opportunities")
    incomplete = [
        item["title"] for item in opportunities
        if not all(item["input_sources"].get(field) for field in ("reach", "impact", "confidence", "effort"))
    ]
    if incomplete:
        raise HTTPException(422, "Review and score every roadmap opportunity with source notes before planning")
    result = await _ai_call("/v1/roadmap/plan", {
        "opportunities": opportunities, "horizons": payload.horizons, "use_llm": payload.use_llm,
    })
    result["filters"] = filters
    artifact_id = ObjectId()
    created_at = datetime.now(timezone.utc)
    result["artifact"] = {
        "id": str(artifact_id), "type": "roadmap-plan", "title": "Product roadmap",
        "version": 1, "created_at": created_at, "updated_at": created_at,
    }
    await database.require().artifacts.insert_one({
        "_id": artifact_id, "workspace_id": workspace_id, "type": "roadmap-plan",
        "title": "Product roadmap", "content": result, "version": 1, "versions": [],
        "created_at": created_at, "updated_at": created_at,
    })
    return result


@app.post("/api/workspaces/{workspace_id}/reports/strategy")
async def strategy_report(workspace_id: str, payload: StrategyReportPayload, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "reports.export")
    records = await _records(workspace_id)
    if not records:
        raise HTTPException(422, "Import feedback before generating a strategy report")
    analysis = await _run_analysis(workspace_id, records)
    analysis["analysis_id"] = analysis.get("run", {}).get("run_id")
    latest_agents = await database.require().agent_runs.find_one(
        {"workspace_id": workspace_id, "analysis_id": analysis["analysis_id"]},
        {"agents": 1, "result.citations": 1}, sort=[("created_at", -1)],
    )
    analysis["agent_findings"] = latest_agents.get("agents", []) if latest_agents else []
    analysis["agent_citations"] = latest_agents.get("result", {}).get("citations", []) if latest_agents else []
    result = await _ai_call("/v1/reports/strategy", {
        "title": payload.title, "records": records, "analysis": analysis,
        "use_llm": payload.use_llm,
    })
    await database.require().artifacts.insert_one({
        "workspace_id": workspace_id, "type": "strategy-report", "title": payload.title,
        "content": result, "created_at": datetime.now(timezone.utc),
    })
    return result


@app.post("/api/workspaces/{workspace_id}/copilot/query")
async def copilot_query(workspace_id: str, payload: CopilotPayload, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "ai.use")
    records = await _filtered_feedback_records(
        workspace_id, await _records(workspace_id, _feedback_limit(user)), payload.filters,
    )
    if not records:
        raise HTTPException(422, "No feedback matches the selected filters")
    return await _ai_call("/v1/copilot/query", {"question": payload.question, "top_k": payload.top_k,
                                                "use_llm": payload.use_llm, "records": records,
                                                "user_role": user.get("role", "user"),
                                                "response_language": payload.response_language})


@app.post("/api/workspaces/{workspace_id}/multi-agent/query")
async def multi_agent_query(workspace_id: str, payload: MultiAgentPayload, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "ai.use")
    records = await _filtered_feedback_records(
        workspace_id, await _records(workspace_id, _feedback_limit(user)), payload.filters,
    )
    if not records:
        raise HTTPException(422, "No feedback matches the selected filters")
    analysis = await _run_analysis(workspace_id, records) if records else None
    result = await _ai_call("/v1/multi-agent/query", {
        "question": payload.question, "top_k": payload.top_k, "use_llm": payload.use_llm,
        "records": records, "user_role": user.get("role", "user"),
        "analysis_id": analysis.get("run", {}).get("run_id") if analysis else None,
        "workspace_analytics": analysis.get("summary") if analysis else None,
        "rice_inputs": payload.rice_inputs,
        "response_language": payload.response_language,
    })
    result["workspace_analytics"] = analysis.get("summary") if analysis else None
    result["filters"] = _workspace_filter_values(payload.filters)
    await _persist_agent_run(workspace_id, payload.question, result)
    return result


@app.post("/api/workspaces/{workspace_id}/multi-agent/query/stream")
async def multi_agent_query_stream(
    workspace_id: str,
    payload: MultiAgentPayload,
    request: Request,
    user: dict = Depends(current_user),
):
    await _workspace(workspace_id, user, "ai.use")
    job_id = await _enqueue_analysis_job(workspace_id, user, "question", payload.model_dump(mode="json"))
    return StreamingResponse(
        _analysis_job_event_stream(workspace_id, job_id, request, include_job_event=True),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/workspaces/{workspace_id}/multi-agent/workspace-query/stream")
async def workspace_multi_agent_query_stream(
    workspace_id: str,
    payload: WorkspaceAgentPayload,
    request: Request,
    user: dict = Depends(current_user),
):
    await _workspace(workspace_id, user, "ai.use")
    job_id = await _enqueue_analysis_job(workspace_id, user, "workspace", payload.model_dump(mode="json"))
    return StreamingResponse(
        _analysis_job_event_stream(workspace_id, job_id, request, include_job_event=True),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/workspaces/{workspace_id}/jira/issue")
async def jira_issue(workspace_id: str, payload: JiraIssuePayload, user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "jira.create")
    return await _ai_call("/v1/jira/issue", payload.model_dump())


@app.post("/api/workspaces/{workspace_id}/explain")
async def explain(workspace_id: str, payload: dict[str, Any], user: dict = Depends(current_user)):
    await _workspace(workspace_id, user, "ai.use")
    text = str(payload.get("text") or "").strip()
    if not text:
        raise HTTPException(422, "Feedback text is required for an explanation")
    result = await _ai_call("/v1/explain", {
        "items": [{"text": text, "rating": payload.get("rating")}],
    })
    explanation = result.get("results", [{}])[0]
    return {
        "explanation": f"The AI label is {explanation.get('label', 'unknown')} with "
                       f"{round(float(explanation.get('confidence', 0)) * 100)}% confidence.",
        **explanation,
    }
