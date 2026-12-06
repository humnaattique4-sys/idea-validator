# Screenshots Checklist (Phase 7)

All captured screenshots are stored in `D:\screenshots\` at `1440x900` via Playwright against the live `kind` cluster (`ui` on `http://localhost:3000`, `gateway` on `http://localhost:8001`).

## Captured Screenshots (Member 2 / Live Cluster)

| File | Owner | URL / Route | Click Steps & Status |
| --- | --- | --- | --- |
| `04-profile.png` | Member 2 | `http://localhost:3000/profile` | Register/login, fill skills, hours/week, weeks, team size, compute, goal, interests, click **Save Profile**. |
| `05-discover.png` | Member 2 | `http://localhost:3000/discover` | Open **Discover** tab, filter by niche/keyword, inspect retrieved `IdeaCard`s. |
| `06-live-run.png` | Member 2 | `http://localhost:3000/validate` | Enter idea title/summary/problem/customer, submit **Validate**, capture live SSE stage stream. |
| `07-insufficient-evidence.png` | Member 2 | `http://localhost:3000/validate` | Shows `INSUFFICIENT_EVIDENCE` verdict state when M9 validators fail hosted `/score` call (see note below). |
| `08-trace.png` | Member 2 | `http://localhost:3000/validate` (Trace drawer/panel) | Inspect M13 run trace records (`40` recorded spans/events from live run). |
| `09-dashboard.png` | Member 2 | `http://localhost:3000/dashboard` | Open **Dashboard** tab showing M7 niche trends / stats. |
| `10-drift-report.png` | Member 2 | Rendered drift markdown/JSON view | Generated from `eval/results/drift-*.json` / `.md` after ingestion. |
| `11-retrieval-results.png` | Member 2 | Retrieval benchmark output | Shows hybrid search Recall@5 (`0.94`), Recall@10 (`0.96`), MRR (`0.94`). |

## Pending Screenshots (Blocked on Member 1 M9 Fix)

| File | Owner | URL / Route | Blocker |
| --- | --- | --- | --- |
| `19-verdict-card.png` | Member 1 + 2 | `http://localhost:3000/validate` | M9 `services/validators/src/clients/http_clients.py` (`HttpHostedModelClient`) posts to `{HOSTED_MODEL_URL}/score` (`404` on Groq) instead of `shared.hosted_openai.chat_json`, causing `INSUFFICIENT_EVIDENCE` instead of `GO`/`PIVOT`/`NO-GO`. |
| `20-challenge.png` | Member 1 + 2 | `http://localhost:3000/validate` (Challenge modal/tab) | Requires a completed `GO`/`PIVOT`/`NO-GO` verdict from `19` to trigger `POST /runs/{id}/challenge`. |
| `21-whatif-v2.png` | Member 1 + 2 | `http://localhost:3000/validate` (What-If controls) | Requires a completed verdict to compute `POST /runs/{id}/whatif` version 2. |

## Port-Forward Commands (if restarted)
```powershell
kubectl port-forward -n idea-validator svc/ui 3000:8080
kubectl port-forward -n idea-validator svc/gateway 8001:8000
```
