# Hand-Labelled Evaluation Set (`eval/labelled/`)

Per Section 10 of `docs/spec/Project_Guide.pdf`:

1. **Both members label independently first:** Member 1 and Member 2 must write real human labels independently (covering clear `GO`, clear `NO-GO`, `BORDERLINE`/`PIVOT`, and thin-evidence `INSUFFICIENT_EVIDENCE` cases), then resolve disagreements and record `labelled_by` and `notes`.
2. **Replace placeholders before tuning:** The initial 5 rows in `labelled_set.json` have `"status": "PLACEHOLDER"` and are skipped automatically by `eval/tune.py`. When replacing a row with a real human label, set `"status": "LABELLED"` and replace `idea_id`, `title`, `summary`, `profile`, `gate_inputs`, `scores`, `expected_verdict`, `labelled_by`, and `notes`.
3. **Strict leakage rule:** Never use any idea from `eval/labelled/` for M10t fine-tuning training data.
4. **Schema parity:** `labelled_set.template.json` and `labelled_set.json` share the exact JSON structure validated by `eval/labelled/schema.py`.
