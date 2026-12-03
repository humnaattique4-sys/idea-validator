# Idea Validator with Go / No-Go

Multi-agent project idea discovery and deterministic validation system running on Kubernetes.

## Repository Layout (Task 1 Scope)

- `shared/schemas/` — Canonical Pydantic v2 contracts matching `docs/spec/Project_Guide.pdf` Section 2, with exported JSON Schemas in `schemas/json/`.
- `config/verdict.yaml` — Kubernetes ConfigMap-ready weights, thresholds, floor, gate rules, challenge penalties, and sensitivity settings.
- `services/verdict/` — **M11 Verdict Engine** (pure deterministic Python + FastAPI, zero LLM calls).
- `.github/workflows/pr-checks.yml` — PR checks (lint, mypy, schema sync, pytest, repo-root Docker build + Trivy scan).
- `docs/ai-usage-log.md` — Log of AI-assisted work and review notes.

## Docker Build Convention

All service images are built from the **repository root** so every service shares `shared/` and `config/` without duplicating schemas:

```bash
docker build -f services/verdict/Dockerfile -t verdict:local .
```

## Local Setup & Verification

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements-dev.txt
python -m shared.schemas.export
ruff check .
mypy shared services/verdict/src
pytest -q
```

Run M11 locally:

```bash
uvicorn services.verdict.src.main:app --host 0.0.0.0 --port 8000
```

Configuration path defaults to `config/verdict.yaml` and can be overridden via `VERDICT_CONFIG_PATH` or `CONFIG_DIR` (for Kubernetes ConfigMap mounts).

## Key M11 Rules Implemented

1. **Challenges before gates & scoring:** Accepted evidence-backed objections reduce dimension score by `0.5` (capped at `-1.0` per dimension, floored at `0.0`) and confidence by `0.1` per accepted objection (floored at `0.0`). Unaccepted or unsupported objections are discarded. Challenges never modify `n_sources` or `n_platforms`.
2. **Hard gates first:** Evaluates `evidence` (≥ 3 sources, ≥ 2 platforms, and non-empty `evidence_ids` per dimension, naming any missing dimension), `feasibility` (`available_hours = hours_per_week * weeks_available * team_size` when `hours_per_week_is_per_person` is `true`), `risk` (legal/safety blocker), and `duplicate` (existing same-user product unless `differentiation >= 3.0`).
3. **Score, confidence, floors, sensitivity, and what-if:** Weighted sum scaled to `[0, 100]`, confidence abstention below `0.5`, floor (`1.5`) enforced on the first five dimensions (`learning` exempt), 14-run sensitivity check (`12` weight perturbations `±20%` + `2` least-confident score perturbations `±1.0`), and minimal-change search (`what_would_make_go` and `POST /whatif`).
