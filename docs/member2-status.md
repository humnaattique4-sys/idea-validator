# Member 2 Final Requirement Status

| Requirement | Status | Evidence / Notes |
| --- | --- | --- |
| M1 Gateway (`services/gateway/`) + Auth/JWT + SSE proxy | **Done** | Implemented & tested (`services/gateway/tests/`); live E2E `register` (201), `login` (200), `PUT /profile` (200), `POST /validate` (200), SSE `/events` (12 events) verified on `kind`. |
| M1 UI (`services/ui/`) | **Done** | React/Vite UI served on `svc/ui:8080` (`localhost:3000`); Playwright screenshots `04`–`09` captured. |
| M2 Profile (`services/profile/`) + Alembic migrations | **Done** | `services/profile/tests/` passing; `PUT /profile` verified live against Postgres. |
| M4 Scouts (`services/scouts/`) | **Done** | Hacker News, GitHub, and Product Hunt collectors + incremental JSONL saving; unit tests passing. |
| M5 Tools (`services/tools/`) | **Done** | Allow-list, Redis token-bucket rate limit, `robots.txt` cache, response cache, retries, M13 `/budget` gate, prompt-injection sanitizer (`sanitize_text`); tests passing. |
| M6i Ingestion (`jobs/ingestion/`) + Drift report | **Done** | Idempotent ingestion (`cards`, `card_sources`, `niches`, `niche_stats`, `chunks` with `pgvector` + `tsvector`), `ingestion_runs`, snapshot JSONL/JSON export, `drift.py` report. |
| M6 Knowledge Base (`services/kb/`) + `GET /cards` + `POST /search` | **Done** | Hybrid `pgvector` + `tsvector` + RRF + `ms-marco-MiniLM-L-6-v2` rerank + Redis cache; `eval/retrieval/test_retrieval_gate.py` (`recall@5 = 0.94`). |
| M13 AgentOps (`services/agentops/`) | **Done** | `/budget`, `/trace`, `/runs/{id}` tracing verified live (`40` trace records recorded during live E2E run). |
| Kubernetes manifests (`k8s/`) + Calico `NetworkPolicy` + Groq Secret | **Done** | `kind` cluster pods `1/1 Running`, `hosted-model-secret` created, `hosted-llm-egress` policy added (`k8s/networkpolicies.yaml`). |
| CI/CD (`.github/workflows/pr-checks.yml`, `Jenkinsfile`) | **Done** | PR checks green; Jenkins green job `idea-validator-delivery #3` & red demo `idea-validator-delivery-red-demo #1` at `http://localhost:8081`. |
| Independent Member 2 labels (`eval/labelled/member2_labels.csv`) | **Done** | All 24 rows labelled (`my_verdict` + `reason`) without reading `eval/labelled/labelled_set.json`. |
| Phase 7 Behaviour Tests (`tests/recordings/`) | **Done** | 4 recorded-fixture tests passing (`ruff`, `mypy`, `pytest tests/recordings -q`). |
| Phase 7 Evaluation Job (`jobs/evaluation/`, `k8s/evaluation-job.yaml`) | **Done** | Job + Guide 4.4 Dockerfile + unit tests (`pytest jobs/evaluation/tests -q`: 2 passed). |
| Phase 7 Docs & ADRs (`README.md`, `docs/decisions/007`–`010`, `docs/screenshots-checklist.md`) | **Done** | Added quickstart, 4 ADRs, screenshot checklist, and this status table. |
| Live full `GO`/`PIVOT`/`NO-GO` Verdict + Challenge/What-If screenshots (`19`, `20`, `21`) | **Partial (Blocked on Member 1 M9)** | M6 gate (`PASS`) and M10 Groq fallback (`200 OK`) work live, but Member 1's M9 `HttpHostedModelClient` calls `{HOSTED_MODEL_URL}/score` (`404` on Groq) instead of `shared.hosted_openai.chat_json`. Documented in [notes-for-member1.md](file:///d:/idea-validator/docs/notes-for-member1.md). |
