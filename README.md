# Idea Validator with Go / No-Go

Multi-agent project idea discovery and deterministic validation system running on Kubernetes.

## Repository Layout

- `shared/schemas/` — Canonical Pydantic v2 contracts matching `docs/spec/Project_Guide.pdf` Section 2, with exported JSON Schemas in `schemas/json/`.
- `shared/guardrails/` — Shared prompt-injection sanitizer and untrusted-data delimiters reused by M9, M12, and M8.
- `shared/nlp/` — Pure-Python deterministic TF-IDF and name/feature similarity helpers reused by M7 and M8.
- `config/verdict.yaml` — Kubernetes ConfigMap-ready weights, thresholds, floor, gate rules, challenge penalties, and sensitivity settings.
- `config/validators.yaml` — Kubernetes ConfigMap-ready timeouts, retry caps, parallelism, and client URL defaults for M9.
- `config/critic.yaml`, `config/budgets.yaml` — Kubernetes ConfigMap-ready M12 critic/input-rail policies and per-run budget caps.
- `config/analyst.yaml` — Kubernetes ConfigMap-ready M7 clustering, trend classification, and gap detection thresholds.
- `config/orchestrator.yaml` — Kubernetes ConfigMap-ready M3 Validate workflow step policies, budget estimates, clarifying question caps, and service URLs.
- `config/ideation.yaml` — Kubernetes ConfigMap-ready M8 debate caps, duplicate thresholds, prompt versions, and service URLs.
- `config/scorer.yaml`, `config/finetune.yaml` — Kubernetes ConfigMap-ready M10 scorer model path/fallback settings and M10t dataset/LoRA/evaluation settings.
- `services/verdict/` — **M11 Verdict Engine** (pure deterministic Python + FastAPI, zero LLM calls).
- `services/validators/` — **M9 Validation Agents** (4 parallel rubric-backed scorers with client interfaces/mocks, sanitizer, feature extractors, and M13 tracing).
- `services/critic/` — **M12 Critic and Guardrails** (`POST /check`, `/challenge`, `/challenge-claim`, `/input-rail`, `/approval-check`, Prometheus `/metrics`, M13 tracing).
- `services/analyst/` — **M7 Niche and Trend Analyst** (order-independent TF-IDF clustering, monthly `niche_stats`, `rising`/`flat`/`saturated` classification, gaps, `/trend-growth`).
- `services/orchestrator/` — **M3 Orchestrator** (lean Validate state machine with U4/U5/U7/U8/U10 gates, SSE `/runs/{id}/events`, M13 tracing, and 501 Discover stub behind `DiscoverWorkflow`).
- `services/ideation/` — **M8 Idea Generator Agents** (Ideator, Gap Analyst, and Skeptic bounded debate loop with duplicate check, M12 verification/budgets, and M13 tracing).
- `services/scorer/` — **M10 Scoring Model Service** (`POST /score`, `/health`, `/ready`, `/metrics`; loads weights from config, validates schema, retries once, falls back to hosted model).
- `jobs/finetune/` — **M10t QLoRA Fine-Tuning Pipeline** (`build_dataset.py`, `review_labels.py`, `train_lora.py`, `evaluate.py`, `finetune_colab.ipynb`).
- `prompts/` — Versioned YAML agent prompts (`ideator.v1.yaml`, `gap_analyst.v1.yaml`, `skeptic.v1.yaml`) and `prompts/loader.py`.
- `rubrics/` — Versioned YAML rubrics for all six dimensions (`demand_pain`, `competition`, `differentiation`, `feasibility`, `risk`, `learning`) and `rubrics/loader.py`.
- `eval/` — Hand-labelled evaluation dataset template (`eval/labelled/labelled_set.template.json`), placeholder evaluation set (`eval/labelled/labelled_set.json`), and read-only tuning script (`eval/tune.py`).
- `.github/workflows/pr-checks.yml` — PR checks (lint, mypy, schema sync, pytest, repo-root Docker build + Trivy scan).
- `docs/ai-usage-log.md` — Log of AI-assisted work and review notes.

## Docker Build Convention

All service images are built from the **repository root** so every service shares `shared/`, `rubrics/`, `prompts/`, and `config/` without duplicating schemas:

```bash
docker build -f services/verdict/Dockerfile -t verdict:local .
docker build -f services/validators/Dockerfile -t validators:local .
docker build -f services/critic/Dockerfile -t critic:local .
docker build -f services/analyst/Dockerfile -t analyst:local .
docker build -f services/orchestrator/Dockerfile -t orchestrator:local .
docker build -f services/ideation/Dockerfile -t ideation:local .
docker build -f services/scorer/Dockerfile -t scorer:local .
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
mypy shared services/verdict/src rubrics eval services/validators/src services/critic/src services/analyst/src services/orchestrator/src prompts services/ideation/src jobs/finetune services/scorer/src
pytest -q
```

## Rubrics & Hand-Labelled Tuning (`rubrics/`, `eval/`)

Before running M11 threshold tuning (`python -m eval.tune`), **Member 1 must write the real evaluation labels themselves, independently from Member 2** (then resolve disagreements together and record `labelled_by` and `notes`, per `docs/spec/Project_Guide.pdf` Section 10). `eval/labelled/labelled_set.json` ships with 24 fictional `DRAFT_FOR_REVIEW` rows (`labelled_by: "UNREVIEWED"`, `expected_verdict: null`: 6 likely `GO`, 6 likely `NO-GO`, 6 borderline, 6 thin-evidence) ready for human review—set `expected_verdict`, `labelled_by`, and switch `"status"` to `"LABELLED"`. Never use ideas from `eval/labelled/` in M10t fine-tuning training data.

`eval/tune.py` skips both `PLACEHOLDER` and `DRAFT_FOR_REVIEW` rows (reporting them clearly), prints a confusion matrix plus the separate count of `Engine GO when Human NO-GO`, and treats `config/verdict.yaml` as **strictly read-only** (`--t-go`, `--t-no`, `--floor` apply in memory only for experiments).

Run M11, M9, M12, M7, M8, or M3 locally:

```bash
uvicorn services.verdict.src.main:app --host 0.0.0.0 --port 8000
uvicorn services.validators.src.main:app --host 0.0.0.0 --port 8001
uvicorn services.critic.src.main:app --host 0.0.0.0 --port 8002
uvicorn services.analyst.src.main:app --host 0.0.0.0 --port 8003
uvicorn services.ideation.src.main:app --host 0.0.0.0 --port 8004
uvicorn services.orchestrator.src.main:app --host 0.0.0.0 --port 8005
uvicorn services.scorer.src.main:app --host 0.0.0.0 --port 8006
```

Copy `.env.example` to `.env` for local overrides (`M6_URL`, `M7_URL`, `M9_URL`, `M10_URL`, `M11_URL`, `M12_URL`, `HOSTED_MODEL_URL`, `CRITIC_JUDGE_URL`, `IDEATION_MODEL_URL`, `IDEATION_FALLBACK_URL`, `M13_URL`, `*_USE_MOCKS`). Config paths default to `config/verdict.yaml`, `config/validators.yaml`, `config/critic.yaml`, `config/budgets.yaml`, `config/analyst.yaml`, `config/ideation.yaml`, and `config/orchestrator.yaml` and can be overridden via `*_CONFIG_PATH` or `CONFIG_DIR` (for Kubernetes ConfigMap mounts).

## Key M11 Rules Implemented

1. **Challenges before gates & scoring:** Accepted evidence-backed objections reduce dimension score by `0.5` (capped at `-1.0` per dimension, floored at `0.0`) and confidence by `0.1` per accepted objection (floored at `0.0`). Unaccepted or unsupported objections are discarded. Challenges never modify `n_sources` or `n_platforms`.
2. **Hard gates first:** Evaluates `evidence` (≥ 3 sources, ≥ 2 platforms, and non-empty `evidence_ids` per dimension, naming any missing dimension), `feasibility` (`available_hours = hours_per_week * weeks_available * team_size` when `hours_per_week_is_per_person` is `true`), `risk` (legal/safety blocker), and `duplicate` (existing same-user product unless `differentiation >= 3.0`).
3. **Score, confidence, floors, sensitivity, and what-if:** Weighted sum scaled to `[0, 100]`, confidence abstention below `0.5`, floor (`1.5`) enforced on the first five dimensions (`learning` exempt), 14-run sensitivity check (`12` weight perturbations `±20%` + `2` least-confident score perturbations `±1.0`), and minimal-change search (`what_would_make_go` and `POST /whatif`).

## Dev & Kubernetes Quickstart (Compose + kind)

### Local Dev Stack (`docker compose`)
```bash
cp .env.example .env
# Populate GITHUB_TOKEN, PRODUCTHUNT_TOKEN, CONTACT_EMAIL, HOSTED_MODEL_API_KEY
docker compose up -d --build
```
- UI: `http://localhost:3000`
- Gateway: `http://localhost:8001` (or `http://localhost:8000` depending on `.env` port mapping)
- Run ingestion (idempotent): `docker compose run --rm ingestion` (or `python -m jobs.ingestion.src.cli`)

### Kubernetes Deployment (`kind` + Calico + `kubectl`)
```bash
# Create namespace, ConfigMaps, Secrets (never commit real secrets), Postgres/Redis, and workloads
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/postgres.yaml -f k8s/redis.yaml
kubectl apply -f k8s/workloads.yaml -f k8s/networkpolicies.yaml
```
If `ingress-nginx-controller` has `<pending>` external IP in `kind`, expose UI and Gateway locally via port-forward:
```bash
kubectl port-forward -n idea-validator svc/ui 3000:8080
kubectl port-forward -n idea-validator svc/gateway 8001:8000
```
Run the offline evaluation harness Job:
```bash
kubectl apply -f k8s/evaluation-job.yaml
```
