import json
from contextvars import ContextVar
from typing import Any, AsyncIterator
import httpx

from ..config import get_settings


request_id_context: ContextVar[str | None] = ContextVar("backend_request_id", default=None)


class AIServiceError(Exception):
    pass


class AIServiceClient:
    async def health(self) -> dict[str, Any]:
        settings = get_settings()
        headers = self._headers("")
        try:
            async with httpx.AsyncClient(base_url=settings.ai_service_url, timeout=5, headers=headers) as client:
                response = await client.get("/health")
        except httpx.HTTPError as exc:
            raise AIServiceError("AI service is unavailable") from exc
        if response.status_code >= 400:
            raise AIServiceError(f"AI service health check returned {response.status_code}")
        try:
            result = response.json()
        except ValueError as exc:
            raise AIServiceError("AI service returned an invalid health response") from exc
        if not isinstance(result, dict):
            raise AIServiceError("AI service returned an invalid health response")
        return result

    async def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        settings = get_settings()
        headers = self._headers(settings.ai_service_api_key)
        try:
            async with httpx.AsyncClient(base_url=settings.ai_service_url, timeout=120) as client:
                response = await client.post(path, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise AIServiceError("AI service is unavailable") from exc
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text[:200])
            except ValueError:
                detail = response.text[:200]
            raise AIServiceError(f"AI service error {response.status_code}: {detail}")
        return response.json()

    async def stream(self, path: str, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        settings = get_settings()
        headers = self._headers(settings.ai_service_api_key)
        timeout = httpx.Timeout(connect=8, read=120, write=30, pool=10)
        try:
            async with httpx.AsyncClient(base_url=settings.ai_service_url, timeout=timeout) as client:
                async with client.stream("POST", path, json=payload, headers=headers) as response:
                    if response.status_code >= 400:
                        body = await response.aread()
                        try:
                            detail = json.loads(body).get("detail", body.decode("utf-8", errors="replace")[:200])
                        except (ValueError, AttributeError):
                            detail = body.decode("utf-8", errors="replace")[:200]
                        raise AIServiceError(f"AI service error {response.status_code}: {detail}")
                    event = "message"
                    data_lines: list[str] = []
                    async for line in response.aiter_lines():
                        if line.startswith("event:"):
                            event = line[6:].strip()
                        elif line.startswith("data:"):
                            data_lines.append(line[5:].strip())
                        elif not line and data_lines:
                            try:
                                data = json.loads("\n".join(data_lines))
                            except ValueError as exc:
                                raise AIServiceError("AI service returned an invalid event") from exc
                            yield {"event": event, "data": data}
                            event = "message"
                            data_lines = []
                    if data_lines:
                        try:
                            data = json.loads("\n".join(data_lines))
                        except ValueError as exc:
                            raise AIServiceError("AI service returned an invalid event") from exc
                        yield {"event": event, "data": data}
        except httpx.HTTPError as exc:
            raise AIServiceError("AI service stream is unavailable") from exc

    @staticmethod
    def _headers(api_key: str) -> dict[str, str]:
        headers = {"X-API-Key": api_key} if api_key else {}
        request_id = request_id_context.get()
        if request_id:
            headers["X-Request-ID"] = request_id
        return headers
