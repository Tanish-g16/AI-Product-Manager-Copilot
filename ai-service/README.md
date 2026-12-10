# PM Copilot AI Service

Python (FastAPI) service that analyzes customer feedback: sentiment, aspects, themes, trends, explanations,
RICE scoring, PRD drafts and evidence-cited Copilot answers. It is called by your **main backend**, not by the browser.

```
React frontend  ->  Main backend (FastAPI + MongoDB, port 8000)  ->  AI service (port 8001)
```

The backend keeps the API key secret, stores results in MongoDB, and enforces login, 2FA and workspace access.

## 1. Run it

```bash
cd ai-service
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env               # then set AI_SERVICE_API_KEY to a long random string
python -m pytest                   # all tests should pass
uvicorn app.main:app --port 8001 --reload
```
Open `http://localhost:8001/docs` for interactive API docs. Try the sample data:

```bash
curl -X POST http://localhost:8001/v1/analyze \
  -H "X-API-Key: YOUR_KEY" -H "Content-Type: application/json" \
  -d @sample_data/sample_request.json
```
Docker: `docker build -t pm-ai . && docker run -p 8001:8001 --env-file .env pm-ai`

## 2. Connect your backend (main FastAPI app)

1. Copy `integration/ai_client.py` into your backend (e.g. `backend/app/services/ai_client.py`).
2. Add to the backend `.env`:
   ```
   AI_SERVICE_URL=http://localhost:8001
   AI_SERVICE_API_KEY=the-same-key-as-the-ai-service
   ```
3. Call it from a route. Example for the frontend's `GET /overview`:
   ```python
   from .services.ai_client import AIServiceClient, AIServiceError
   ai = AIServiceClient()

   @router.get("/overview")
   async def overview(user=Depends(current_user)):
       records = await db.feedback_records.find({"workspace_id": user.workspace_id}).to_list(20000)
       payload = [{"id": str(r["_id"]), "text": r["text"], "source": r["source_type"],
                   "timestamp": r["timestamp"].isoformat(), "rating": r.get("rating")} for r in records]
       try:
           result = await ai.analyze(payload, granularity="week")
       except AIServiceError as e:
           raise HTTPException(502, str(e))
       await db.analysis_runs.insert_one({"workspace_id": user.workspace_id, **result["run"], "summary": result["summary"]})
       return result   # map to the frontend Overview shape (see table below)
   ```
4. Both uploaded files and marketplace/API-sourced reviews go through the same `analyze` call.
   Normalize them into `{id, text, source, timestamp, rating}` records first.

## 3. Connect the React frontend

The frontend never calls this service directly. Point `VITE_API_URL` at the main backend and have it return data from the
AI service. Mapping to the screens built earlier:

| Frontend screen | Main backend route | AI service endpoint |
|---|---|---|
| Overview (KPIs, trend, themes) | `GET /overview` | `POST /v1/analyze` (`summary`, `trend`, `themes`) |
| Evidence drawer | `GET /feedback?ids=...` | none (read stored records by `evidence_ids`) |
| Opportunities and RICE | `POST /opportunities/score` | `POST /v1/opportunities/score` |
| PRD studio | `POST /artifacts/prd` | `POST /v1/prd` |
| Ask Copilot | `POST /copilot/query` | `POST /v1/copilot/query` |
| "Why this label?" | `POST /explain` | `POST /v1/explain` |

## 4. Endpoints (all `/v1/*` need header `X-API-Key`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness (no key needed) |
| GET | `/v1/info` | Active sentiment backend and LLM provider |
| POST | `/v1/analyze` | Full pipeline: dedupe, sentiment, aspects, themes, trend, insights |
| POST | `/v1/retrieve` | Workspace-scoped TF-IDF evidence retrieval with record IDs and scores |
| POST | `/v1/explain` | Per-word contributions for texts |
| POST | `/v1/opportunities/score` | RICE ranking with warnings |
| POST | `/v1/prd` | Schema-validated PRD draft with provenance |
| POST | `/v1/user-stories` | Development-ready user stories and acceptance criteria |
| POST | `/v1/roadmap/plan` | Model-written milestone narratives with deterministic evidence-ranked horizons |
| POST | `/v1/reports/strategy` | Executive summary, strategic priorities, risks and next steps |
| POST | `/v1/copilot/query` | Answer from supplied reviews with citations, or abstain; accepts optional `response_language` |
| POST | `/v1/multi-agent/query` | Four specialist agents and evidence-checked synthesis; accepts optional `response_language` |
| POST | `/v1/jira/issue` | Validate a Jira draft or create it in Jira Cloud when `create=true` |

Request records: `{"id": "r1", "text": "...", "source": "Amazon", "timestamp": "2026-10-01T10:00:00Z", "rating": 4}`.
Only `id` and `text` are required. Errors: 401 bad key, 413 too many records, 422 invalid input. Your backend should return 502 if this service fails.

## 5. How the AI works (and its limits)

- **Sentiment:** offline lexicon model with negation, intensifiers and star-rating blending. Works without downloads.
  Optional Hugging Face model: `pip install -r requirements-transformers.txt`, set `SENTIMENT_BACKEND=transformers` and
  `SENTIMENT_MODEL=<model id>`. This path is NOT tested in this package (no model download was possible); test it on your data.
- **Explainability:** the score is a sum of word contributions, so the explanation is exact for the lexicon model (SHAP-style).
  For the transformers backend the words shown still come from the lexicon (approximate).
- **Aspects:** keyword baseline (edit `app/engines/aspects.py`). **Themes:** TF-IDF + KMeans; labels are automatic hints. If imported records include a `product_id` path (for example `case/earbuds`), workspace analysis also returns product-path rollups with issue-theme and sentiment counts. These rollups do not merge distinct issue themes.
- **Confidence values are heuristics, not calibrated probabilities.** Small samples are flagged. Reviews show what customers
  said, not technical root causes. Measure macro-F1 on a labelled sample (100-300 rows) before trusting results.
- **LLM-generated drafts and reports:** configure `LLM_PROVIDER=groq|gemini|openrouter`, a provider-supported `LLM_MODEL`,
  and its API key. Requests that require generation use the real configured model. With
  `LLM_ALLOW_DETERMINISTIC_FALLBACK=false` (the default), a missing provider returns HTTP 503 and invalid or failed model
  output returns an upstream error; deterministic templates are never represented as model responses. Set
  `LLM_ALLOW_DETERMINISTIC_FALLBACK=true` only when intentionally accepting clearly labelled deterministic drafts.
  The service validates structured responses and cited IDs before returning them. Review provider data terms before sending
  customer feedback to any hosted model.
- **Multi-agent Copilot:** `/v1/multi-agent/query` runs evidence, strategy, prioritization, and delivery agents. Independent
  strategy and prioritization calls run concurrently; delivery is skipped unless sourced RICE inputs and sufficient distinct
  evidence make it ready. The service returns agent provider/model and completion status, citations, and deterministic RICE
  rankings. A workspace-wide analysis is triggered by feedback changes, not repeated after each question.
- **Response language:** Copilot accepts `response_language` values `en`, `as`, `bn`, `brx`, `doi`, `gu`, `hi`, `kn`, `ks`,
  `kok`, `mai`, `ml`, `mni`, `mr`, `ne`, `or`, `pa`, `sa`, `sat`, `sd`, `ta`, `te`, and `ur`. The selected language is a
  prompt instruction for model-written narrative; schema keys, enum values, IDs, numeric values, and original evidence are
  preserved. A configured language-capable provider is required for non-English answers. Synthetic language scores and
  equal quality across languages are not claimed; validate with representative, native-reviewed examples.
- **Strategy reports and roadmaps:** the LLM writes concise strategy and milestone narratives, while aggregate statistics,
  ranking, horizons, evidence IDs, and execution fields remain computed or supplied by the workspace. Model-written numbers
  and IDs are checked against the supplied data before the response is accepted.
- **RICE:** opportunities must provide reach, impact (1-3), confidence (0-1), and effort (>0). The service calculates
  `reach * impact * confidence / effort`, ranks descending, and returns assumptions, dependencies, and warnings beside each score.
  A request may also provide a custom weighted framework. Criteria are normalized against their configured scale and
  weighted deterministically; the response includes the framework and component values used.
- **User stories:** `/v1/user-stories` returns a validated story format with a user role, business value, evidence IDs,
  priority, dependencies and testable acceptance criteria. Deterministic drafts are available only when explicitly enabled.
- **Roadmap planning:** `/v1/roadmap/plan` uses deterministic ranking to assign Now/Next/Later horizons and a configured
  model to write milestone recommendations. Execution tracking includes baseline and actual outcome fields.
- **Strategy reports:** `/v1/reports/strategy` produces an executive summary, customer signal, strategic priorities,
  risks and recommended next steps from supplied analysis and records.
- **Jira:** set `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, and `JIRA_PROJECT_KEY`. A draft is returned without credentials;
  send the validated issue to `/v1/jira/issue` with `create=true` to create it through Jira Cloud REST API v3.

## 6. Production checklist

- `APP_ENV=production` (the service refuses to start without `AI_SERVICE_API_KEY`). Use a long random key kept in a secrets manager.
- Run it on a private network reachable only from the backend. Put HTTPS and rate limits in front (reverse proxy).
- Large datasets: send batches up to `MAX_RECORDS` (default 20000); run long analyses as a background job in your backend.
- The service stores nothing and does not log review text.

## 7. Offline evaluation

Run `python -m pytest tests/test_evaluations.py -q` to check a small synthetic sentiment set and retrieval ranking cases.
These tests are deterministic and require no provider credentials. They are regression checks, not a substitute for
measuring precision, recall, and calibration on a representative, human-labeled sample from your own product.
