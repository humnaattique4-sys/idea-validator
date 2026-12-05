# Hand-Labelled Evaluation Set (`eval/labelled/`)

Per Section 10 of `docs/spec/Project_Guide.pdf`:

1. **Both members label independently first:** Member 1 and Member 2 must write real human labels independently (covering clear `GO`, clear `NO-GO`, `BORDERLINE`/`PIVOT`, and thin-evidence `INSUFFICIENT_EVIDENCE` cases), then resolve disagreements and record `labelled_by` and `notes`.
2. **Review drafts before tuning:** `labelled_set.json` contains 24 fictional `DRAFT_FOR_REVIEW` rows (`labelled_by: "UNREVIEWED"`, `expected_verdict: null`, split evenly across 6 likely `GO`, 6 likely `NO-GO`, 6 `BORDERLINE`/close-call, and 6 thin-evidence scenarios). `eval/tune.py` automatically skips both `PLACEHOLDER` and `DRAFT_FOR_REVIEW` rows and reports them. For each row, Member 1 and Member 2 should inspect the scenario independently, replace `expected_verdict` with a human verdict (`"GO"`, `"PIVOT"`, `"NO-GO"`, or `"INSUFFICIENT_EVIDENCE"`), update `labelled_by` and `notes`, and switch `"status"` from `"DRAFT_FOR_REVIEW"` to `"LABELLED"`.
3. **Strict leakage rule:** Never use any idea from `eval/labelled/` for M10t fine-tuning training data.
4. **Schema parity:** `labelled_set.template.json` and `labelled_set.json` share the exact JSON structure validated by `eval/labelled/schema.py`.
