# Notes for Member 1

Action items and interface decisions needed before Phase 2 integration.

## 1. M6 `POST /search` vs `IdeaCard` retrieval (`services/analyst/src/clients/http_clients.py`, `services/ideation/src/clients/http_clients.py`)
- **Files & lines:**
  - `services/analyst/src/clients/http_clients.py` lines 20-41 (`HttpM6Client.fetch_cards`)
  - `services/ideation/src/clients/http_clients.py` lines 31-51 (`HttpM6Client.fetch_cards`)
- **Problem:** Both M7 and M8 call `M6 POST /search` with `{"query": "*", "filters": {}}` and expect `IdeaCard` objects under `"cards"` or `"items"`. However, M9 (`services/validators/src/clients/http_clients.py` lines 25-44) calls `M6 POST /search` expecting `EvidenceItem` objects under `"items"` (matching Guide Section 3: *"M6 POST /search: Returns ranked evidence items with ids"*).
- **Suggested fix:** Have M6 expose `GET /cards` (with optional `source`, `niche`, `limit`, `offset` query params) for bulk `IdeaCard` retrieval, and update M7/M8 `fetch_cards()` to call `GET /cards`. Until then, M6 `POST /search` can return `{"items": [EvidenceItem, ...], "cards": [IdeaCard, ...]}` if `query == "*"` as a temporary bridge, but `GET /cards` is cleaner.

## 2. Service URL Environment Variable Names (`.env.example`, `config/*.yaml`)
- **Files & lines:**
  - `.env.example` lines 8-12, 23-24 (`M6_URL`, `M10_URL`, `M13_URL`, `M7_URL`, `M12_URL`)
- **Problem:** Your services read `M6_URL` and `M13_URL`, whereas our K8s/platform plan uses `KB_URL` and `AGENTOPS_URL` (and `TOOLS_URL`, `VERDICT_URL`, etc.).
- **Suggested fix:** Either standardize on `M6_URL`/`M13_URL` across all K8s ConfigMaps or read `os.getenv("KB_URL") or os.getenv("M6_URL")` (and `AGENTOPS_URL` / `M13_URL`) so both work seamlessly. Let's agree on one canonical set in `docs/api-contracts.md`.

## 3. Shared Schemas Location (`shared/schemas/` vs `libs/schemas/`)
- **Problem:** Your branches define schemas in `shared/schemas/` and export JSON schemas to `schemas/json/`. My Phase 1 deliverable creates an installable package at `libs/schemas/` (with `libs/schemas/json/`) reusing your exact model names and field definitions.
- **Suggested fix:** Once PR #1 (`feat/m11-verdict-engine`) and your stacked branches merge, let's decide whether to keep `libs/schemas/` as the single canonical installable package and point `shared/schemas/` imports to it (or vice versa) so there is only one source of truth.

## 4. M8 WIP Branch Lint Errors (`origin/feat/m8-ideation`)
- **Files & lines:**
  - `services/ideation/src/clients/http_clients.py:3` (`I001` import sorting)
  - `services/ideation/src/services/agent_runner.py:175` (`E501` line > 100 chars)
  - `services/ideation/src/services/ideation_service.py:495` (`E501` line > 100 chars)
- **Problem:** `ruff check .` fails with 3 errors on `feat/m8-ideation`.
- **Suggested fix:** Run `ruff check --fix` and wrap the two long lines before opening the M8 PR.
