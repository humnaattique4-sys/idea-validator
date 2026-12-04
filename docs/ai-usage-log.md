# AI-Usage Log

| Date | Tool | What you asked for | What you changed | Why |
| --- | --- | --- | --- | --- |
| 2026-12-04 | Antigravity | Phase 1: review Member 1 branches, create `libs/schemas` + JSON exports + tests, write `docs/member1-review.md`, `docs/api-contracts.md`, and `docs/notes-for-member1.md` | | Establish shared Pydantic v2 contracts and document Member 1 integration findings before Phase 2 |
| 2026-12-04 | Antigravity | Phase 2: `docker-compose.yml`, `.env.example`, M2 `services/profile` (Alembic + Redis cache), M13 `services/agentops` (JSONL + `traces_index` + budgets + registry + Prometheus + replay CLI), `libs/trace_client` | | Implement persistent storage, versioned caching, observability, and local dev stack |
| 2026-12-04 | Antigravity | Phase 3: M5 `services/tools` (allow-list, Redis rate limit, `robots.txt`, cache, retries, M13 budget, sanitiser) and M4 `services/scouts` (HN, GitHub, Product Hunt via M5) + background collection | | Enforce safe internet access and collect 1,500+ raw items across 3 official APIs |
