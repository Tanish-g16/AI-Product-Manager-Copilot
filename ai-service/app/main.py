import logging
import json
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from . import __version__
from .config import get_settings
from .engines.scoring import score_opportunities
from .engines.sentiment import LEXICON_ENGINE, get_sentiment_engine, top_words
from .llm.providers import LLMConfigurationError, LLMError, close_http_client, get_provider
from .schemas import (AnalyzeRequest, AnalyzeResponse, CopilotRequest, CopilotResponse, ExplainRequest,
                      JiraIssueRequest, MultiAgentRequest, MultiAgentResponse, PRDRequest, PRDResponse,
                      RoadmapRequest, RoadmapResponse, RetrieveRequest, ScoreRequest, StrategyReportRequest,
                      StrategyReportResponse, UserStoryRequest, UserStoryResponse)
from .security import require_api_key
from .services import copilot, jira, multi_agent, pipeline, prd, roadmap, strategy, user_stories
from .engines.retrieval import retrieve

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("ai.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    if s.env == "production" and not s.api_key:
        raise RuntimeError("AI_SERVICE_API_KEY is required when APP_ENV=production")
    get_sentiment_engine(s)  # fail fast if the configured backend cannot load
    try:
        yield
    finally:
        await close_http_client()


app = FastAPI(title="PM Copilot AI Service", version=__version__, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=get_settings().cors_origins, allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key", "X-Request-ID"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex
    request.state.request_id = rid
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    rid = getattr(request.state, "request_id", "-")
    log.exception("Unhandled error request_id=%s", rid)
    return JSONResponse({"detail": "Internal server error", "request_id": rid}, status_code=500)


@app.exception_handler(LLMConfigurationError)
async def llm_configuration_error(request: Request, exc: LLMConfigurationError):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.exception_handler(LLMError)
async def llm_provider_error(request: Request, exc: LLMError):
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.get("/health")
def health():
    return {"status": "ok", "version": __version__}


protected = [Depends(require_api_key)]


@app.get("/v1/info", dependencies=protected)
def info():
    s = get_settings()
    provider = get_provider(s)
    return {
        "version": __version__, "sentiment_backend": get_sentiment_engine(s).name,
        "llm_provider": provider.name if provider else "none",
        "llm_model": provider.model if provider else None,
        "llm_ready": provider is not None,
        "max_records": s.max_records,
    }


@app.post("/v1/analyze", response_model=AnalyzeResponse, dependencies=protected)
def analyze_route(req: AnalyzeRequest):
    s = get_settings()
    if len(req.records) > s.max_records:
        raise HTTPException(status_code=413, detail=f"Too many records (max {s.max_records})")
    return pipeline.analyze(req, s)


@app.post("/v1/retrieve", dependencies=protected)
def retrieve_route(req: RetrieveRequest):
    matches = retrieve(req.query, [record.text for record in req.records], req.top_k)
    return {"results": [{"id": req.records[index].id, "score": score, "text": req.records[index].text}
                        for index, score in matches]}


@app.post("/v1/explain", dependencies=protected)
def explain_route(req: ExplainRequest):
    results = []
    for item in req.items:
        res = LEXICON_ENGINE.analyze(item.text, item.rating)
        results.append({
            "label": res.label, "score": res.score, "confidence": res.confidence,
            "contributions": top_words(res, 10),
            "method": "Additive word contributions from the lexicon model (exact for this model, SHAP-style).",
        })
    return {"results": results}


@app.post("/v1/opportunities/score", dependencies=protected)
def score_route(req: ScoreRequest):
    return {"ranked": score_opportunities(req.opportunities, req.framework)}


@app.post("/v1/prd", response_model=PRDResponse, dependencies=protected)
async def prd_route(req: PRDRequest):
    return await prd.generate_prd(req, get_settings())


@app.post("/v1/user-stories", response_model=UserStoryResponse, dependencies=protected)
async def user_stories_route(req: UserStoryRequest):
    return await user_stories.generate(req, get_settings())


@app.post("/v1/roadmap/plan", response_model=RoadmapResponse, dependencies=protected)
async def roadmap_route(req: RoadmapRequest):
    return await roadmap.plan(req, get_settings())


@app.post("/v1/reports/strategy", response_model=StrategyReportResponse, dependencies=protected)
async def strategy_route(req: StrategyReportRequest):
    s = get_settings()
    if len(req.records) > s.max_records:
        raise HTTPException(status_code=413, detail=f"Too many records (max {s.max_records})")
    return await strategy.report(req, s)


@app.post("/v1/copilot/query", response_model=CopilotResponse, dependencies=protected)
async def copilot_route(req: CopilotRequest):
    s = get_settings()
    req.records = req.records[:10 if req.user_role == "user" else 1000]
    if len(req.records) > s.max_records:
        raise HTTPException(status_code=413, detail=f"Too many records (max {s.max_records})")
    return await copilot.answer(req, s)


@app.post("/v1/multi-agent/query", response_model=MultiAgentResponse, dependencies=protected)
async def multi_agent_route(req: MultiAgentRequest):
    s = get_settings()
    req.records = req.records[:10 if req.user_role == "user" else 1000]
    if len(req.records) > s.max_records:
        raise HTTPException(status_code=413, detail=f"Too many records (max {s.max_records})")
    return await multi_agent.answer(req, s)


@app.post("/v1/multi-agent/query/stream", dependencies=protected)
async def multi_agent_stream_route(req: MultiAgentRequest):
    s = get_settings()
    req.records = req.records[:10 if req.user_role == "user" else 1000]
    if len(req.records) > s.max_records:
        raise HTTPException(status_code=413, detail=f"Too many records (max {s.max_records})")

    async def events():
        try:
            async for event in multi_agent.answer_stream(req, s):
                yield f"event: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
        except Exception:
            log.exception("Multi-agent stream failed")
            yield 'event: error\ndata: {"detail":"Multi-agent analysis failed. Please retry."}\n\n'

    return StreamingResponse(
        events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/v1/jira/issue", dependencies=protected)
async def jira_issue_route(req: JiraIssueRequest):
    if not req.create:
        return {"created": False, "payload": jira.issue_payload(req, req.project_key or get_settings().jira_project_key)}
    try:
        return await jira.create_issue(req, get_settings())
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
