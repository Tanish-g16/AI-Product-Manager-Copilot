"""Copy this file into your main FastAPI backend. It is the only place that talks to the AI service."""
from __future__ import annotations

import os
from typing import Any, Optional

import httpx


class AIServiceError(Exception):
    pass


class AIServiceClient:
    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None,
                 timeout: float = 120.0, transport: Optional[httpx.AsyncBaseTransport] = None):
        self.base_url = (base_url or os.getenv("AI_SERVICE_URL", "http://localhost:8001")).rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("AI_SERVICE_API_KEY", "")
        self.timeout = timeout
        self._transport = transport

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {"X-API-Key": self.api_key} if self.api_key else {}
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout, transport=self._transport) as client:
            try:
                r = await client.post(path, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                raise AIServiceError(f"AI service unreachable: {type(exc).__name__}") from exc
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text[:200]
            raise AIServiceError(f"AI service error {r.status_code}: {detail}")
        return r.json()

    # Send JSON-safe dicts, e.g. record.model_dump(mode="json")
    async def analyze(self, records: list[dict], **options: Any) -> dict:
        return await self._post("/v1/analyze", {"records": records, **options})

    async def explain(self, items: list[dict]) -> dict:
        return await self._post("/v1/explain", {"items": items})

    async def score_opportunities(self, opportunities: list[dict]) -> dict:
        return await self._post("/v1/opportunities/score", {"opportunities": opportunities})

    async def multi_agent(self, question: str, records: list[dict], top_k: int = 8, use_llm: bool = True) -> dict:
        return await self._post("/v1/multi-agent/query", {
            "question": question, "records": records, "top_k": top_k, "use_llm": use_llm,
        })

    async def create_jira_issue(self, issue: dict) -> dict:
        return await self._post("/v1/jira/issue", issue)

    async def generate_prd(self, title: str, evidence: list[dict], **options: Any) -> dict:
        return await self._post("/v1/prd", {"title": title, "evidence": evidence, **options})

    async def ask_copilot(self, question: str, records: list[dict], **options: Any) -> dict:
        return await self._post("/v1/copilot/query", {"question": question, "records": records, **options})
