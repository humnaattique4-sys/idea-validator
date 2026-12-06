# Notes for Member 1

Action items and interface decisions needed before Phase 2 integration.

## 1. M6 `POST /search` vs `IdeaCard` retrieval (`services/analyst/src/clients/http_clients.py`, `services/ideation/src/clients/http_clients.py`)
- **Files & lines:**
  - `services/analyst/src/clients/http_clients.py` lines 20-41 (`HttpM6Client.fetch_cards`)
  - `services/ideation/src/clients/http_clients.py` lines 31-51 (`HttpM6Client.fetch_cards`)
- **Problem:** Both M7 and M8 call `M6 POST /search` with `{"query": "*", "filters": {}}` and expect `IdeaCard` objects under `"cards"` or `"items"`. However, M9 (`services/validators/src/clients/http_clients.py` lines 25-44) calls `M6 POST /search` expecting `EvidenceItem` objects under `"items"` (matching Guide Section 3: *"M6 POST /search: Returns ranked evidence items with ids"*).
- **Decision (2026-12-04):** M6 will expose `GET /cards` (query params: `source`, `niche`, `date_from`, `date_to`, `limit`, `offset`) returning `CardsListResponse` (`cards: list[IdeaCard]`, `total`, `limit`, `offset`). `POST /search` stays `EvidenceItem`-only. Please update M7 and M8 `fetch_cards()` to call `GET /cards` instead of `POST /search` with `query="*"`.

## 2. Service URL Environment Variable Names (`.env.example`, `config/*.yaml`)
- **Files & lines:**
  - `.env.example` lines 8-12, 23-24 (`M6_URL`, `M10_URL`, `M13_URL`, `M7_URL`, `M12_URL`)
- **Problem:** Your services read `M6_URL` and `M13_URL`, whereas our K8s/platform plan uses `KB_URL` and `AGENTOPS_URL` (and `TOOLS_URL`, `VERDICT_URL`, etc.).
- **Decision (2026-12-04):** We have standardized on your convention everywhere: `M1_URL` ... `M13_URL` (plus `DATABASE_URL`, `REDIS_URL`). No changes needed in your `.env.example` or `config/*.yaml`.

## 3. Shared Schemas Location (`shared/schemas/` vs `libs/schemas/`)
- **Problem:** Your branches define schemas in `shared/schemas/` and export JSON schemas to `schemas/json/`. My Phase 1 deliverable creates an installable package at `libs/schemas/` (with `libs/schemas/json/`) reusing your exact model names and field definitions.
- **Decision (2026-12-04):** `libs/schemas/` (`idea-validator-schemas`) is the single canonical schema package. Please switch imports in your modules from `shared/schemas/` to `libs/schemas/` after PR #1 merges.

## 4. M8 WIP Branch Lint Errors (`origin/feat/m8-ideation`)
- **Files & lines:**
  - `services/ideation/src/clients/http_clients.py:3` (`I001` import sorting)
  - `services/ideation/src/services/agent_runner.py:175` (`E501` line > 100 chars)
  - `services/ideation/src/services/ideation_service.py:495` (`E501` line > 100 chars)
- **Problem:** `ruff check .` fails with 3 errors on `feat/m8-ideation`.
- **Suggested fix:** Run `ruff check --fix` and wrap the two long lines before opening the M8 PR.

## 5. Local real-service validation needs hosted scoring configuration
- **Observed:** The full Docker stack starts with mocks disabled and all `/ready` checks pass. A gateway `/validate` run reaches M9 but all six dimensions abstain with `HostedModel base_url is not configured`; no local scorer weights are mounted, and the composed `HOSTED_MODEL_URL` / `HOSTED_MODEL_API_KEY` values are empty. The run therefore returns `INSUFFICIENT_EVIDENCE` rather than a scored verdict.
- **Evidence gate:** This run retrieved 9 evidence items, but all were from one platform; M11 requires at least 2 platforms. A broader or differently scoped query is needed to exercise a normal verdict.
- **Discover generation:** The real M8 service also has empty primary and fallback model URLs in `config/ideation.yaml`, and the compose environment supplies no hosted endpoint or key. The Discover page can list KB cards, but its Generate action has no configured real model to call.
- **Needed for UI end-to-end:** Configure a real hosted scoring endpoint and credentials (or provide real M10 weights and mount them at `SCORER_MODEL_PATH`), then rerun. No Member 1 service code was changed for this finding.

## 6. Phase 6 Dockerfile audit (Guide 4.4)
- **Checked:** Every `services/*/Dockerfile` plus the M6i ingestion image. Module requirements files use exact `==` package pins, and service images use a repo-root build context.
- **Member 1 follow-ups:** `services/gateway/Dockerfile` uses a mutable `python:3.12-slim` tag, has no `services/gateway/.dockerignore`, and upgrades pip without a version pin. The gateway app image should pin the base by digest and pin its build toolchain.
- **UI follow-ups:** `services/ui/Dockerfile` still uses mutable `node:20-alpine` and `nginx:1.27-alpine` tags and runs `npm install` instead of `npm ci`. I added a Dockerfile-specific ignore file, exact direct npm versions, and a lockfile. The ignore file addresses the workstation `node_modules` collision in this root-context build; switch the Dockerfile to digest-pinned bases and `npm ci`.
- **Other Member 1 services:** `services/analyst`, `critic`, `ideation`, `orchestrator`, `scorer`, `validators`, and `verdict` use multi-stage builds and non-root runtime users, but their Python base references are floating tags rather than digests. Their dependency requirements are exact pins.
- **Member 2 fixes in this phase:** Pinned Python bases by digest in profile, KB, AgentOps, tools, scouts, and ingestion; added KB and ingestion Dockerfile-specific ignore files; added a pinned, non-root M10t job image. All images continue to build from the repository root.

---

## Live Cluster & Groq Integration Findings (`2026-12-06`)

1. **M9 `HttpHostedModelClient` does not support `HOSTED_MODEL_MODE=openai` (blocks real verdicts):**
   - `services/scorer/src/clients/clients.py` (M10) uses `shared.hosted_openai.chat_json` and successfully scored `competition` and `feasibility` via Groq (`openai/gpt-oss-20b`, `200 OK`).
   - However, `services/validators/src/clients/http_clients.py` (M9) still posts to `{HOSTED_MODEL_URL}/score` for `demand_pain`, `differentiation`, `risk`, and `learning`, returning `Client error '404 Not Found' for url 'https://api.groq.com/openai/v1/score'` and forcing M3 to return `INSUFFICIENT_EVIDENCE` even when `evidence_gate` passes (`n_sources=10, n_platforms=3`).
   - **Fix needed:** Wire `shared.hosted_openai.chat_json` (when `openai_mode_enabled()`) into `services/validators/src/clients/http_clients.py` (`HttpHostedModelClient`), `services/ideation/src/clients/http_clients.py` (currently posts to `/generate`), and `services/critic/src/clients/http_clients.py` (currently posts to `/judge`).
2. **M3 `estimated_hours` in `ValidateRequest`:** When `estimated_hours` is omitted by the UI, `insufficient_evidence.missing_fields` reports `["estimated_hours"]`; M3 or the UI should either provide a default/estimated value or accept `estimated_hours` from the form.
3. **Groq rate-limit & M9/M3/UI patch (`docs/patches/groq-rate-limit-m9-m3.patch`):**
   - `services/validators/src/clients/http_clients.py` (`HttpHostedModelClient.score`): added `openai_mode_enabled()` support via `shared.hosted_openai.chat_json` with compact `EVIDENCE` (`item.evidence_id`, `item.source`, `item.quote`) and `VALID_EVIDENCE_IDS` so Groq does not 404 on `/score` or return empty `evidence_ids`.
   - `shared/hosted_openai.py`: added `asyncio.Semaphore(1)` + `429` retry/backoff to stay under Groq free-tier TPM/RPM limits.
   - `config/validators.yaml` & `config/orchestrator.yaml`: increased `m6.timeout_s` (`12s`/`10s`) and `steps.scorers.timeout_s` / `clients.m9.timeout_s` (`35s`) so parallel M6+M10+Groq calls do not time out.
   - `services/gateway/src/routes.py` & `services/ui/src/pages/ValidatePage.tsx`: forwarded `estimated_hours` from the UI form and fixed `pending_questions[0]` / `/answer` payload shape.
