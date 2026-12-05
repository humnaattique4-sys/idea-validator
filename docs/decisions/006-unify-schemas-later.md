# Keep both schema packages until all module PRs merge, then unify in one PR

Status: Accepted
Context: Member 1 built `shared/schemas/` across M3, M7, M8, M9, M10, M11, and M12 (now merged into `main`), while Member 2 built `libs/schemas/` (`idea-validator-schemas`) in PR #3 (`feat/shared-schemas`) and stacked M2, M13, M5, M4, M6i, and M6 on it. Rewriting imports and Dockerfiles across 10+ services right now would cause widespread merge conflicts and slow down deadline delivery.
Options: (1) Immediately rewrite all Member 1 services and Dockerfiles to import `libs/schemas/` before merging PR #3/#18/#20, (2) Keep both `shared/schemas/` and `libs/schemas/` temporarily until all module PRs are merged, then open one dedicated "unify schemas" PR, (3) Delete `libs/schemas/` and abandon package-level schema versioning.
Decision: Keep both `shared/schemas/` and `libs/schemas/` in place until all open module PRs merge to `main`, then open one dedicated `chore/unify-schemas` PR that consolidates all Pydantic v2 models into `libs/schemas/`, updates service imports and Dockerfiles, and removes `shared/schemas/`.
Why: Unblocks PR #3, #18, and #20 without breaking any existing service or Dockerfile, while preserving a clean, single-source-of-truth target (`libs/schemas/`) for integration.
Cost: Temporary duplication of overlapping schema definitions (`IdeaCard`, `EvidenceItem`, `StudentProfile`, `DimensionScore`, `Verdict`, `TraceRecord`) until the unification PR lands; mitigated because field names and JSON contracts are already aligned.
AI use: Drafted by AI, decision and trade-offs reviewed by us.
