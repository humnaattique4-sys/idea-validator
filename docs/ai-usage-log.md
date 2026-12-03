# AI-Usage Log

Tracks AI-assisted contributions per task as required by Section 1.3 of `Project.pdf` and Section 11.2 of `Project_Guide.pdf`. Student changes and rationales are filled in only by the team members during review.

| Date | Tool | What AI wrote | What Member 1 should review | Member 1 changes | Why |
| --- | --- | --- | --- | --- | --- |
| 2026-12-03 | Antigravity (Gemini 4 Hydrogen) | Task 1 (`feat/m11-verdict-engine`): shared Pydantic schemas (`shared/schemas/`) and JSON schema exports (`schemas/json/`), `config/verdict.yaml`, M11 Verdict Engine service (`services/verdict/` layered routes/services/repositories, multi-stage Python 3.12 Dockerfile, `.dockerignore`), 23 pytest tests (`shared/tests/`, `services/verdict/tests/`), `.github/workflows/pr-checks.yml`, `pyproject.toml`, `requirements-dev.txt`, and `README.md`. | Review `config/verdict.yaml` weights/thresholds/feasibility multiplier (`hours_per_week_is_per_person`), challenge-before-gates ordering and confidence/score penalty rules in `services/verdict/src/services/verdict_engine.py`, `GateInputs` fields and `evidence_ids` gate check in `shared/schemas/verdict.py`, and the repo-root Docker build convention in `.github/workflows/pr-checks.yml`. | _(Pending human review)_ | _(Pending human review)_ |
