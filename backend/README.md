# Prodexa main backend

This service is the browser-facing FastAPI application. It owns authentication,
workspace authorization, MongoDB persistence, file ingestion, and calls the
internal AI service. The browser must never call the AI service directly.

It also exposes authenticated workspace workflows for PRDs, user stories,
configurable opportunity scoring, roadmap planning, executive strategy reports,
Copilot queries, and Jira issue preparation. Generated artifacts and scoring
runs are persisted in MongoDB after workspace authorization. Saved PRDs and user
stories support structured edits through `PUT /api/workspaces/{workspace_id}/artifacts/{artifact_id}`,
optimistic concurrency via `expected_version`, revision listing and restore via
`/versions` endpoints. Each successful edit preserves the previous document
snapshot; generated evidence citations and workspace sentiment context remain
read-only. The frontend exports saved product documents as Markdown.
Every backend response includes an `X-Request-ID` for support and log correlation;
the same identifier is forwarded to the internal AI service without logging feedback text.

Product manager access requests use the `analyst` backend role and remain
pending until an administrator approves or declines them. Administrative access
lifecycle endpoints require the `admin` role and record actions in `audit_logs`.
New product manager workspaces receive the permissions needed for the PRD,
user-story, report, and Jira workflows exposed by the UI.
Approval request and decision emails are sent through the configured SMTP
service to active admin accounts and the applicant. If delivery fails, the API
returns the notification status while preserving the dashboard request or
access decision. The authenticated `/api/admin/health` endpoint probes MongoDB
and the internal AI service without exposing the AI API key to the browser.

Feedback validation now supports a validate-preview-
confirm contract through `/feedback/validate`, `/feedback/import/confirm`, and
`/feedback/imports/{import_id}`; direct import remains available for compatible
clients.
CSV and JSON feedback imports may include an optional `product_id` or
`product_path` field. Product paths are preserved for workspace-level grouping;
the AI service reports issue themes separately within each product group.

## Run

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

Set `MONGODB_URI`, `JWT_SECRET`, and `AI_SERVICE_URL` in `.env`. MongoDB Atlas
credentials are not committed to this repository.

Google and Microsoft sign-in can be enabled by registering OAuth applications
with each provider and setting `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
`MICROSOFT_CLIENT_ID`, and `MICROSOFT_CLIENT_SECRET` in `backend/.env`.
Register these exact callback URLs with the providers:

- Google: `http://localhost:8000/api/auth/oauth/google/callback`
- Microsoft: `http://localhost:8000/api/auth/oauth/microsoft/callback`

Set `BACKEND_PUBLIC_URL` to the backend's public origin and use its matching
callback URL in each provider console outside local development. Microsoft
defaults to the `common` tenant to accept both work/school and personal
accounts; set `MICROSOFT_TENANT_ID` to a tenant ID to restrict sign-in.
Set `OAUTH_SESSION_SECRET` to a separate, long random secret. Provider secrets
must remain server-side and must not be added to frontend environment variables.

OAuth sign-in provisions a workspace on first registration. Product Manager
accounts continue to require administrator approval, and administrator accounts
cannot be self-registered. Google accounts require a verified email. Microsoft
accounts are matched to an existing account only when Microsoft explicitly
returns a verified email; otherwise the provider identity is kept separate to
avoid linking accounts based on an unverified address.

For Gmail SMTP, set `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER`,
`SMTP_PASSWORD` to the 16-character Gmail app password (remove display spaces),
and `MAIL_FROM` to the sender address. Encode reserved characters in
`MONGODB_URI` credentials before saving the URI. Rotate any credentials that
were pasted into chat or other exposed locations.

At least one active user with the `admin` role must exist for request emails to
be addressed. AI token consumption and per-agent accuracy are not currently
persisted or exposed by the AI service.

The backend is pinned to Python 3.13 via `.python-version`. Start the AI
service separately on port 8001 with its own `AI_SERVICE_API_KEY`; the browser
only talks to this backend on port 8000.
