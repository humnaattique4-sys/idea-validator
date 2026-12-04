# API Contracts (`idea-validator`)

Canonical HTTP, SSE, service-discovery, and ID contracts across all modules (M1–M13), aligned with `docs/spec/Project_Guide.pdf` Sections 2–3 and Member 1's implemented schemas.

---

## 1. Service Names, Ports, and Environment Variables

All backend services listen on **port `8000`** and expose:
- `GET /health` -> `200 {"status": "ok", "service": "<name>"}`
- `GET /ready` -> `200 {"status": "ready", ...}` (or `503` when dependencies/config are not ready)
- `GET /metrics` -> Prometheus text (`text/plain; version=0.0.4; charset=utf-8`) or JSON

| Module | Service Name (K8s DNS) | Port | Canonical Env Var |
| --- | --- | --- | --- |
| M1 UI | `ui` | `80` / `8080` | `M1_URL` (gateway URL via runtime `config.js`) |
| M1 API Gateway | `gateway` | `8000` | `M1_URL` |
| M2 Profile, Session & Cache | `profile` | `8000` | `M2_URL` |
| M3 Orchestrator | `orchestrator` | `8000` | `M3_URL` |
| M4 Scout Agents | `scouts` | `8000` / CronJob | `M4_URL` |
| M5 Tool Layer | `tools` | `8000` | `M5_URL` |
| M6 Knowledge Base | `kb` | `8000` | `M6_URL` |
| M7 Niche & Trend Analyst | `analyst` | `8000` | `M7_URL` |
| M8 Idea Generator | `ideation` | `8000` | `M8_URL` |
| M9 Validation Agents | `validators` | `8000` | `M9_URL` |
| M10 Scoring Model | `scorer` | `8000` | `M10_URL` |
| M11 Verdict Engine | `verdict` | `8000` | `M11_URL` |
| M12 Critic & Guardrails | `critic` | `8000` | `M12_URL` |
| M13 AgenticOps | `agentops` | `8000` | `M13_URL` |
| Postgres 16 + pgvector | `postgres` | `5432` | `DATABASE_URL` |
| Redis 7 | `redis` | `6379` | `REDIS_URL` |

---

## 2. Canonical ID Formats

| Entity | Format | Example |
| --- | --- | --- |
| User | `u_<id>` | `u_12` |
| Idea Card (M6) | `card_<short_hash>` | `card_8f21` |
| Evidence Chunk (M6) | `card_<short_hash>#c<index>` | `card_8f21#c2` |
| Run (M2/M3/M13) | `run_<id>` | `run_90` |
| Idea (M2/M11) | `idea_<id>` | `idea_5` |
| Verdict (M2) | `v_<id>` | `v_14` |

---

## 3. Public Endpoints (M1 API Gateway)

### `POST /auth/register`
Request:
```json
{ "email": "student@nu.edu.pk", "password": "strong-password" }
```
Response (`201`):
```json
{ "user_id": "u_12", "email": "student@nu.edu.pk", "access_token": "<jwt>" }
```

### `POST /auth/login`
Request:
```json
{ "email": "student@nu.edu.pk", "password": "strong-password" }
```
Response (`200`):
```json
{ "user_id": "u_12", "access_token": "<jwt>", "token_type": "bearer" }
```

### `GET /profile`
Response (`200`):
```json
{
  "user_id": "u_12",
  "skills": ["python", "react"],
  "hours_per_week": 10,
  "weeks_available": 12,
  "team_size": 2,
  "compute": "laptop",
  "goal": "portfolio",
  "interests": ["education"]
}
```

### `PUT /profile`
Request:
```json
{
  "user_id": "u_12",
  "skills": ["python", "react", "postgres"],
  "hours_per_week": 15,
  "weeks_available": 12,
  "team_size": 2,
  "compute": "free_gpu",
  "goal": "portfolio",
  "interests": ["education", "devtools"]
}
```
Response (`200`):
```json
{
  "user_id": "u_12",
  "profile_version": 2,
  "skills": ["python", "react", "postgres"],
  "hours_per_week": 15,
  "weeks_available": 12,
  "team_size": 2,
  "compute": "free_gpu",
  "goal": "portfolio",
  "interests": ["education", "devtools"]
}
```

### `POST /discover`
Request:
```json
{ "niche": "devtools" }
```
Response (`202`):
```json
{ "run_id": "run_90", "status": "queued" }
```

### `POST /validate`
Request:
```json
{
  "idea_title": "FastTable Export",
  "idea_text": "One-click CSV and Parquet export for large university portal tables."
}
```
Response (`202`):
```json
{ "run_id": "run_91", "idea_id": "idea_5", "status": "queued" }
```

### `GET /runs/{id}`
Response (`200`):
```json
{
  "run_id": "run_91",
  "user_id": "u_12",
  "kind": "validate",
  "status": "completed",
  "idea_id": "idea_5",
  "profile_version": 2,
  "rubric_version": "r1",
  "cost_usd": 0.014,
  "latency_ms": 3420.5,
  "created_at": "2026-12-04T14:00:00Z",
  "updated_at": "2026-12-04T14:00:03Z",
  "error": null
}
```

### `GET /runs/{id}/events` (SSE Stream)
Response (`text/event-stream`). Every event uses the `RunEvent` shape:
```
event: agent_started
data: {"run_id":"run_91","event":"agent_started","seq":1,"ts":"2026-12-04T14:00:00Z","agent":"demand_pain_scorer","data":{"stage":"scorers"}}

event: tool_call
data: {"run_id":"run_91","event":"tool_call","seq":2,"ts":"2026-12-04T14:00:01Z","agent":"demand_pain_scorer","data":{"tool":"search_kb","query":"table export slow","hits":6}}

event: llm_call
data: {"run_id":"run_91","event":"llm_call","seq":3,"ts":"2026-12-04T14:00:02Z","agent":"demand_pain_scorer","data":{"model":"scorer-lora@v2","tokens_in":812,"tokens_out":140}}

event: cost_update
data: {"run_id":"run_91","event":"cost_update","seq":4,"ts":"2026-12-04T14:00:02Z","agent":"orchestrator","data":{"cost_usd":0.008,"budget_limit_usd":0.50}}

event: approval_required
data: {"run_id":"run_91","event":"approval_required","seq":5,"ts":"2026-12-04T14:00:02Z","agent":"orchestrator","data":{"action":"deep_scout","estimated_cost_usd":0.18,"reason":"Projected cost exceeds budget cap"}}

event: question
data: {"run_id":"run_91","event":"question","seq":6,"ts":"2026-12-04T14:00:03Z","agent":"intake","data":{"question_id":"q_1","prompt":"Target users: students or instructors?"}}

event: verdict
data: {"run_id":"run_91","event":"verdict","seq":7,"ts":"2026-12-04T14:00:04Z","agent":"verdict_engine","data":{"idea_id":"idea_5","version":1,"verdict":"GO","score":72.5}}

event: error
data: {"run_id":"run_91","event":"error","seq":8,"ts":"2026-12-04T14:00:04Z","agent":"orchestrator","data":{"message":"M10 timed out, fell back to hosted model"}}

event: done
data: {"run_id":"run_91","event":"done","seq":9,"ts":"2026-12-04T14:00:05Z","agent":"orchestrator","data":{"status":"completed"}}
```

### `POST /runs/{id}/answer`
Request:
```json
{ "question_id": "q_1", "answer": "University students exporting course schedules." }
```
Response (`200`):
```json
{ "run_id": "run_91", "status": "running" }
```

### `POST /runs/{id}/approve`
Request:
```json
{ "approved": true, "reason": "Proceed with deep scout" }
```
Response (`200`):
```json
{ "run_id": "run_91", "approved": true, "status": "running" }
```

### `POST /ideas/{id}/challenge`
Request:
```json
{ "claim_id": "c_1", "claim": "Existing tools lack Parquet export.", "evidence_ids": ["card_8f21#c2"] }
```
Response (`200`):
```json
{
  "run_id": "run_91",
  "idea_id": "idea_5",
  "claim_id": "c_1",
  "claim": "Existing tools lack Parquet export.",
  "action": "defend",
  "supported": true,
  "reason": "Quote in card_8f21#c2 explicitly mentions CSV-only export.",
  "valid_evidence_ids": ["card_8f21#c2"],
  "invented_evidence_ids": [],
  "injection_flags": []
}
```

### `POST /ideas/{id}/whatif`
Request:
```json
{ "apply_best_change": true, "increment_version": true }
```
Response (`200`): `Verdict` object for `version: 2` (same shape as M11 `POST /whatif`).

### `GET /ideas`
Response (`200`):
```json
{
  "ideas": [
    { "idea_id": "idea_5", "title": "FastTable Export", "source": "own", "latest_version": 2, "latest_verdict": "GO", "score": 73.5 }
  ]
}
```

### `GET /ideas/{id}/versions`
Response (`200`):
```json
{
  "idea_id": "idea_5",
  "versions": [
    { "version": 1, "verdict": "PIVOT", "score": 68.0, "created_at": "2026-12-04T14:00:05Z" },
    { "version": 2, "verdict": "GO", "score": 73.5, "created_at": "2026-12-04T14:02:10Z" }
  ]
}
```

### `GET /compare?left=idea_5&right=idea_6`
Response (`200`):
```json
{
  "left": { "idea_id": "idea_5", "version": 2, "verdict": "GO", "score": 73.5, "scores": [] },
  "right": { "idea_id": "idea_6", "version": 1, "verdict": "PIVOT", "score": 61.0, "scores": [] }
}
```

### `GET /metrics`
Response (`200`, `text/plain; version=0.0.4`): Prometheus counters and histograms (`gateway_requests_total`, `verdict_cache_hits_total`, `run_cost_usd_sum`, etc.).

---

## 4. Internal Service Endpoints

### M5 Tool Layer (`POST /fetch`)
Request:
```json
{ "url": "https://hacker-news.firebaseio.com/v0/topstories.json", "source": "hackernews" }
```
Response (`200`):
```json
{
  "url": "https://hacker-news.firebaseio.com/v0/topstories.json",
  "status_code": 200,
  "cache_hit": false,
  "sanitized_text": "...",
  "injection_stripped": false,
  "fetched_at": "2026-12-04T14:00:00Z"
}
```

### M6 Knowledge Base (`POST /search`, `GET /cards`)

#### `POST /search` (EvidenceItem-only)
Request:
```json
{
  "query": "slow table export",
  "filters": { "source": ["hackernews"], "niche": ["devtools"], "date_from": "2026-01-01" },
  "top_k": 5
}
```
Response (`200`):
```json
{
  "items": [
    {
      "evidence_id": "card_8f21#c2",
      "card_id": "card_8f21",
      "quote": "Export is slow on large tables",
      "source": "hackernews",
      "url": "https://news.ycombinator.com/item?id=1",
      "retrieved_at": "2026-12-04T14:00:00Z"
    }
  ],
  "total": 1,
  "cache_hit": false,
  "latency_ms": 18.4
}
```

#### `GET /cards` (IdeaCard list with filters & paging)
Query parameters: `source` (optional), `niche` (optional), `date_from` (optional), `date_to` (optional), `limit` (default `50`, 1–500), `offset` (default `0`).

Example: `GET /cards?source=hackernews&niche=devtools&limit=50&offset=0`

Response (`200`):
```json
{
  "cards": [
    {
      "id": "card_8f21",
      "name": "ExampleApp",
      "summary": "One line on what it does",
      "problem": "Export is slow on large tables",
      "customer": "Data analysts",
      "niche_tags": ["devtools"],
      "stage": "launched",
      "funding_usd": 1500000,
      "source": "hackernews",
      "url": "https://news.ycombinator.com/item?id=1",
      "published_at": "2026-03-02",
      "fetched_at": "2026-11-10",
      "text": "Cleaned text used for embeddings"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0
}
```

### M10 Scoring Model (`POST /score`)
Request:
```json
{
  "rubric": { "dimension": "demand_pain", "version": 1 },
  "rubric_version": "demand_pain@v1",
  "idea": { "id": "idea_5", "name": "FastTable Export", "summary": "...", "problem": "...", "customer": "...", "niche_tags": ["devtools"], "stage": "unknown", "funding_usd": null, "source": "own", "url": "https://example.com", "published_at": "2026-12-04", "fetched_at": "2026-12-04", "text": "..." },
  "evidence": [ { "evidence_id": "card_8f21#c2", "card_id": "card_8f21", "quote": "Export is slow", "source": "hackernews", "url": "https://news.ycombinator.com/item?id=1", "retrieved_at": "2026-12-04T14:00:00Z" } ],
  "features": { "n_sources": 4, "trend_growth": 0.31 }
}
```
Response (`200`):
```json
{
  "dimension": "demand_pain",
  "score": 3.5,
  "confidence": 0.7,
  "evidence_ids": ["card_8f21#c2"],
  "features": { "n_sources": 4, "trend_growth": 0.31 },
  "reason": "Recurring complaint in card_8f21#c2.",
  "rubric_version": "demand_pain@v1",
  "model": "scorer-lora@v2"
}
```

### M11 Verdict Engine (`POST /verdict`, `POST /whatif`)
Request (`POST /verdict`): `VerdictRequest` (see `libs/schemas/json/verdict_request.schema.json`).
Response (`200`): `Verdict` (see `libs/schemas/json/verdict.schema.json`).

### M12 Critic & Guardrails (`POST /check`, `/challenge`, `/challenge-claim`, `/input-rail`, `/approval-check`)
Request (`POST /check`):
```json
{
  "run_id": "run_91",
  "claims": [{ "claim_id": "c_1", "claim": "Export is slow", "evidence_ids": ["card_8f21#c2"] }],
  "evidence": [{ "evidence_id": "card_8f21#c2", "card_id": "card_8f21", "quote": "Export is slow", "source": "hackernews", "url": "https://news.ycombinator.com/item?id=1", "retrieved_at": "2026-12-04T14:00:00Z" }],
  "use_judge": true
}
```
Response (`200`):
```json
{
  "run_id": "run_91",
  "results": [
    { "claim_id": "c_1", "claim": "Export is slow", "supported": true, "reason": "Supported by card_8f21#c2", "valid_evidence_ids": ["card_8f21#c2"], "invented_evidence_ids": [], "quote_overlap": 1.0, "downgraded_by_judge": false, "judge_fallback_used": false }
  ],
  "injection_flags": []
}
```

### M13 AgenticOps (`POST /trace`, `GET /runs/{id}/trace`)
Request (`POST /trace`):
```json
{
  "run_id": "run_90",
  "step_id": 12,
  "parent_step": 9,
  "agent": "competition_scorer",
  "kind": "tool_call",
  "tool": "search_kb",
  "input": { "query": "export" },
  "output": { "hits": 5 },
  "tokens_in": 812,
  "tokens_out": 140,
  "cost_usd": 0.0004,
  "latency_ms": 930.0,
  "retries": 0,
  "model": "scorer-lora@v2",
  "prompt_version": null,
  "cache_hit": false,
  "fallback": false,
  "error": null,
  "ts": "2026-12-04T14:00:00Z"
}
```
Response (`201`):
```json
{ "status": "recorded", "run_id": "run_90", "step_id": 12 }
```
Response (`GET /runs/{id}/trace`, `200`):
```json
{
  "run_id": "run_90",
  "records": [ /* list of TraceRecord */ ],
  "total_cost_usd": 0.0004,
  "total_tokens_in": 812,
  "total_tokens_out": 140,
  "total_latency_ms": 930.0
}
```
