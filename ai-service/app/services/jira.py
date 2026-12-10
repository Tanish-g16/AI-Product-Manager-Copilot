from __future__ import annotations

from typing import Any

import httpx

from ..config import Settings
from ..schemas import JiraIssueRequest


def issue_payload(req: JiraIssueRequest, project_key: str) -> dict[str, Any]:
    description = req.description
    if req.acceptance_criteria:
        description += "\n\nAcceptance criteria:\n" + "\n".join(f"- {item}" for item in req.acceptance_criteria)
    return {
        "fields": {
            "project": {"key": project_key},
            "summary": req.summary,
            "description": {"type": "doc", "version": 1, "content": [{
                "type": "paragraph", "content": [{"type": "text", "text": description}]
            }]},
            "issuetype": {"name": req.issue_type},
            "labels": req.labels,
        }
    }


async def create_issue(req: JiraIssueRequest, settings: Settings) -> dict[str, Any]:
    project_key = req.project_key or settings.jira_project_key
    if not all((settings.jira_base_url, settings.jira_email, settings.jira_api_token, project_key)):
        raise ValueError("Jira creation requires JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, and JIRA_PROJECT_KEY")
    payload = issue_payload(req, project_key)
    try:
        async with httpx.AsyncClient(timeout=settings.llm_timeout) as client:
            response = await client.post(
                f"{settings.jira_base_url}/rest/api/3/issue",
                json=payload,
                auth=(settings.jira_email, settings.jira_api_token),
                headers={"Accept": "application/json", "Content-Type": "application/json"},
            )
    except httpx.HTTPError as exc:
        raise ValueError("Jira is unavailable") from exc
    if response.status_code >= 400:
        raise ValueError(f"Jira returned HTTP {response.status_code}")
    data = response.json()
    return {"created": True, "key": data.get("key"), "url": f"{settings.jira_base_url}/browse/{data.get('key')}"}
