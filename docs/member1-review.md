# Member 1 Code Review (`humnaattique4-sys/idea-validator`)

Reviewed branches fetched from `origin` on 2026-12-04:
- `origin/feat/m11-verdict-engine` (PR #1, OPEN)
- `origin/feat/rubrics-eval-set` (stacked on `feat/m11-verdict-engine`)
- `origin/feat/m9-validators` (stacked on `feat/rubrics-eval-set`)
- `origin/feat/m12-critic` (stacked on `feat/m9-validators`)
- `origin/feat/m7-analyst` (stacked on `feat/m12-critic`)
- `origin/feat/m8-ideation` (stacked on `feat/m7-analyst`, marked `wip(ideation): draft service layer, untested`)

---

## 1. Exposed Services, Endpoints, Shapes, and Ports

Every implemented service runs on **port `8000`**, exposes `GET /health` and `GET /ready`, and uses `ConfigDict(extra="forbid")` on all Pydantic v2 models in `shared/schemas/`.

### M11 Verdict Engine (`services/verdict/`)
- **Port:** `8000`
- **Probes:**
  - `GET /health` -> `{"status": "ok", "service": "verdict"}`
  - `GET /ready` -> `{"status": "ready", "service": "verdict", "engine_version": str, "profile_weights_version": str}` (503 if `config/verdict.yaml` invalid)
- **Endpoints:**
  - `POST /verdict`
    - Request: `VerdictRequest` (`idea_id`, `version`, `run_id`, `scores` [6 unique `DimensionScore`], `profile` [`StudentProfile`], `gate_inputs` [`GateInputs`], `challenges` [`list[ChallengeObjection]`], `config` [`VerdictConfigOverride | None`])
    - Response: `Verdict` (Guide Section 2.3 fields + `gate_reasons: dict[str, str]`, `verdict_reason: str`)
  - `POST /whatif`
    - Request: `WhatIfRequest` (extends `VerdictRequest` with `score_overrides`, `score_deltas`, `estimated_hours_override`, `apply_best_change`, `increment_version`)
    - Response: `Verdict`

### Rubrics & Evaluation (`rubrics/`, `eval/`)
- Library and offline tuning scripts (not an HTTP service).
- `rubrics/*.v1.yaml`: 6 versioned dimension rubrics (`demand_pain`, `competition`, `differentiation`, `feasibility`, `risk`, `learning`) loaded and validated by `rubrics/loader.py`.
- `eval/tune.py` and `eval/labelled/labelled_set.json`: threshold/weight tuning and confusion-matrix evaluation.

### M9 Validation Agents (`services/validators/`)
- **Port:** `8000`
- **Probes:**
  - `GET /health` -> `{"status": "ok", "service": "validators"}`
  - `GET /ready` -> `{"status": "ready", "service": "validators", "version": str, "rubrics_loaded": "6", "mode": "mock" | "http"}`
- **Endpoints:**
  - `POST /validate-scores`
    - Request: `ValidateScoresRequest` (`idea: IdeaCard`, `profile: StudentProfile`, `run_id: str`)
    - Response: `ValidateScoresResponse` (`run_id`, `idea_id`, `scores: list[DimensionScore]`, `abstains: list[AbstainResult]`, `injection_flags: list[str]`) — enforces all 6 dimensions covered across `scores` + `abstains`, and every `DimensionScore` has non-empty `evidence_ids`.

### M12 Critic & Guardrails (`services/critic/`)
- **Port:** `8000`
- **Probes & Metrics:**
  - `GET /health` -> `{"status": "ok", "service": "critic"}`
  - `GET /ready` -> `{"status": "ready", "service": "critic", "version": str, "max_cost_usd": str, "mode": "mock" | "http"}`
  - `GET /metrics` -> Prometheus text (`text/plain; version=0.0.4; charset=utf-8`)
- **Endpoints:**
  - `POST /check` -> `ClaimCheckRequest` (`run_id`, `claims: list[ClaimInput]`, `evidence: list[EvidenceItem]`, `use_judge: bool`) -> `ClaimCheckResponse` (`run_id`, `results: list[ClaimCheckResult]`, `injection_flags`)
  - `POST /challenge` -> `ChallengeCheckRequest` (`run_id`, `objections: list[SkepticObjectionInput]`, `evidence: list[EvidenceItem]`, `use_judge: bool`) -> `ChallengeCheckResponse` (`run_id`, `accepted_objections: list[ChallengeObjection]`, `rejected_objections: list[ChallengeObjection]`, `injection_flags`)
  - `POST /challenge-claim` -> `U8ChallengeRequest` (`run_id`, `idea_id`, `claim_id`, `claim`, `evidence_ids`, `evidence`, `use_judge`) -> `U8ChallengeResponse` (`action: "defend" | "remove"`, `supported`, `reason`, `valid_evidence_ids`, `invented_evidence_ids`, `injection_flags`)
  - `POST /input-rail` -> `InputRailRequest` (`run_id`, `kind: "idea" | "answer"`, `text`) -> `InputRailResponse` (`allowed`, `reason`, `sanitized_text`, `injection_detected`, `injection_flags`)
  - `POST /approval-check` -> `ApprovalCheckRequest` (`run_id`, `current_cost_usd`, `estimated_next_cost_usd`, `current_steps`, `current_tokens`, `current_pages`) -> `ApprovalCheckResponse` (`decision: "allow" | "require_approval"`, `projected_cost_usd`, `budget_limit_cost_usd`, `exceeded_limits`, `reason`)

### M7 Niche & Trend Analyst (`services/analyst/`)
- **Port:** `8000`
- **Probes & Metrics:**
  - `GET /health` -> `{"status": "ok", "service": "analyst"}`
  - `GET /ready` -> `{"status": "ready", "service": "analyst", "version": str, "mode": "mock" | "http"}`
  - `GET /metrics` -> Prometheus text (`text/plain; version=0.0.4; charset=utf-8`)
- **Endpoints:**
  - `POST /analyze` -> `AnalyzeRequest` (`run_id`, `cards: list[IdeaCard] | None`, `use_m6: bool`, `m6_query`, `m6_filters`) -> `AnalyzeResponse` (`run_id`, `analyzed_at`, `card_count`, `niches`, `niche_stats`, `gaps`)
  - `GET /niches` -> `NichesListResponse` (`last_analyzed_at`, `niches: list[NicheSummary]`)
  - `GET /gaps` -> `GapsListResponse` (`last_analyzed_at`, `gaps: list[NicheGap]`)
  - `POST /trend-growth` -> `TrendGrowthRequest` (`run_id`, `idea`, `niche_id`, `niche_tags`, `text`) -> `TrendGrowthResponse` (`matched`, `trend_growth`, `niche_id`, `niche_name`, `status`, `card_ids`, `reason`)

### M8 Idea Generator (`services/ideation/`, WIP on `feat/m8-ideation`)
- Drafted `services/`, `repositories/`, `clients/`, `prompts/*.v1.yaml`, and `shared/schemas/ideation.py` (`GenerateRequest` / `GenerateResponse` for `POST /generate`).
- Not yet implemented: `routes/`, `main.py`, `Dockerfile`, `requirements.txt`, and `tests/`.

---

## 2. Expectations from Member 2's Modules

### M6 Knowledge Base (`M6_URL`, default `http://kb:8000`)
- **M9 (`services/validators/src/clients/http_clients.py`):** Calls `POST /search` with `{"query": str, "filters": dict}`. Expects either a JSON list or `{"items": [...]}` where each item validates as `EvidenceItem` (`evidence_id`, `card_id`, `quote`, `source`, `url`, `retrieved_at`).
- **M7 (`services/analyst/src/clients/http_clients.py`):** Calls `POST /search` with `{"query": "*", "filters": {}}`. Expects either a JSON list or `{"cards": [...]}` or `{"items": [...]}` where each item validates as `IdeaCard` (`id`, `name`, `summary`, `problem`, `customer`, `niche_tags`, `stage`, `funding_usd`, `source`, `url`, `published_at`, `fetched_at`, `text`).
- **M8 (`services/ideation/src/clients/http_clients.py`):** `fetch_cards` calls `POST /search` expecting `IdeaCard` items under `"cards"` or `"items"`; `search_evidence` calls `POST /search` expecting `EvidenceItem` items under `"items"`.

### M13 AgenticOps (`M13_URL`, default `http://agentops:8000`)
- **M9, M12, M7, M8** all call `POST /trace` with `TraceRecord.model_dump(mode="json")`.
- `TraceRecord` in `shared/schemas/trace.py` includes: `run_id`, `step_id`, `parent_step`, `agent`, `kind` (`"tool_call" | "llm_call" | "decision"`), `tool`, `input`, `output`, `tokens_in`, `tokens_out`, `cost_usd`, `latency_ms` (`float`), `retries`, `model`, `prompt_version` (`str | None`), `cache_hit` (`bool`), `fallback` (`bool`), `error`, `ts`.

### M2 Profile, Session & Cache / Redis
- None of Member 1's services (M11, M9, M12, M7, M8) call M2 or Redis directly; they receive `StudentProfile` and `run_id` in request payloads (expected to be passed by M3 Orchestrator / M1 Gateway).

### Environment Variable Names (`.env.example` & `config/*.yaml`)
- Service URLs: `M6_URL`, `M7_URL`, `M10_URL`, `M12_URL`, `M13_URL`
- External model URLs/keys: `HOSTED_MODEL_URL`, `HOSTED_MODEL_API_KEY`, `CRITIC_JUDGE_URL`, `CRITIC_JUDGE_API_KEY`, `IDEATION_MODEL_URL`, `IDEATION_MODEL_API_KEY`, `IDEATION_FALLBACK_URL`, `IDEATION_FALLBACK_API_KEY`
- Config & mock toggles: `VERDICT_CONFIG_PATH`, `VALIDATORS_CONFIG_PATH`, `VALIDATORS_USE_MOCKS`, `CRITIC_CONFIG_PATH`, `BUDGETS_CONFIG_PATH`, `CRITIC_USE_MOCKS`, `ANALYST_CONFIG_PATH`, `ANALYST_USE_MOCKS`, `IDEATION_CONFIG_PATH`, `IDEATION_USE_MOCKS`

### ID Formats Used
- `IdeaCard.id`: `card_xxxx` (e.g., `card_8f21`)
- `EvidenceItem.evidence_id`: `card_xxxx#cN` (e.g., `card_8f21#c2`)
- `run_id`: `run_xx` (e.g., `run_90`)
- `idea_id`: `idea_x` (e.g., `idea_5`)

---

## 3. Dockerfile Pattern Check (Guide Section 4.4)

Checked `services/verdict/Dockerfile`, `services/validators/Dockerfile`, `services/critic/Dockerfile`, and `services/analyst/Dockerfile`:
- **Multi-stage:** Yes (`FROM python:3.12-slim AS build` -> `pip install --no-cache-dir --prefix=/install -r requirements.txt` -> `FROM python:3.12-slim`).
- **Non-root user:** Yes (`RUN useradd --create-home --shell /bin/sh app` + `USER app`).
- **Pinned dependencies:** Yes, all `services/*/requirements.txt` pin exact versions (`fastapi==0.165.1`, `pydantic==2.14.4`, `uvicorn==0.55.0`, `PyYAML==6.0.4`, `httpx==0.29.0`).
- **Repo-root build:** Yes (`docker build -f services/<name>/Dockerfile .`), with `.dockerignore` in root and per-service directories, `EXPOSE 8000`, and `CMD ["uvicorn", "services.<name>.src.main:app", "--host", "0.0.0.0", "--port", "8000"]`.
- **Matches Guide Section 4.4:** Yes.

---

## 4. Mismatches with Guide / Cross-Module Issues

1. **M6 `POST /search` payload vs return type ambiguity:**
   - M9 calls `POST /search` expecting `EvidenceItem` objects (`items`).
   - M7 and M8 `fetch_cards` also call `POST /search` (with `query="*"`) expecting `IdeaCard` objects (`cards` or `items`).
   - Guide Section 3 defines `M6 POST /search` as returning "ranked evidence items with ids". M6 should expose `GET /cards` (or `POST /cards/query`) for full `IdeaCard` retrieval, or `POST /search` can include `"cards"` when requested, so M7/M8 and M9 do not collide on `"items"`.
2. **Service URL environment variable names:**
   - Member 1 used `M6_URL` and `M13_URL` instead of `KB_URL` and `AGENTOPS_URL`. All services and K8s ConfigMaps should standardize on one naming convention (or support both).
3. **Shared schemas package location:**
   - Member 1 placed shared schemas in `shared/schemas/` and JSON exports in `schemas/json/`. Phase 1 requires `libs/schemas/` (installable Python package) and `libs/schemas/json/`.
4. **`TraceRecord` schema extensions:**
   - `shared/schemas/trace.py` adds `prompt_version: str | None = None` and `fallback: bool = False`, and types `latency_ms` as `float` (Guide Section 2.3 example shows integer `930`). Backwards-compatible if M13 accepts `float` and optional fields.
5. **M8 WIP branch lint errors:**
   - `origin/feat/m8-ideation` currently has 3 `ruff` errors (`I001` in `services/ideation/src/clients/http_clients.py:3`, `E501` in `services/ideation/src/services/agent_runner.py:175` and `services/ideation/src/services/ideation_service.py:495`).

---

## 5. Test, Lint, and Type-Check Results

Executed in isolated worktrees using Python 3.12.10 and `requirements-dev.txt` (`pytest==9.2.0`, `ruff==0.17.6`, `mypy==2.4.1`):

- **`origin/feat/m7-analyst`** (contains M11, rubrics/eval, M9, M12, M7):
  - `pytest -q`: **62 passed** (in 5.99s)
  - `ruff check .`: **All checks passed** (exit 0)
  - `mypy shared services/verdict/src rubrics eval services/validators/src services/critic/src services/analyst/src`: **Success: no issues found in 80 source files** (exit 0)
- **`origin/feat/m8-ideation`** (adds WIP M8):
  - `pytest -q`: **63 passed** (in 6.42s; no M8 tests exist yet)
  - `ruff check .`: **3 errors** in `services/ideation/` (exit 1)
  - `mypy ... services/ideation/src`: **Success: no issues found in 95 source files** (exit 0)
