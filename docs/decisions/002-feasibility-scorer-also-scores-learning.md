# One scorer handles both Feasibility and Learning in M9

Status: Accepted
Context: The spec names four parallel scorers but the verdict needs six scores.
Options: (1) Fifth scorer for Learning, (2) Feasibility scorer also scores Learning, (3) Competition scorer also scores Learning
Decision: Option 2, so exactly four scorers run in parallel (1+2+2+1 = 6).
Why: Both dimensions depend on the student's profile (skills, hours, compute), so they share the same features and evidence.
Cost: Two rubrics in one scorer. A bug there affects two dimensions, so each dimension keeps its own rubric version and tests.
AI use: Drafted by AI, options checked and edited by us.
