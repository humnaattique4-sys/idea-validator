# ADR 010: Jenkins Polling-Based Delivery Pipeline

- **Date:** 2026-12-06
- **Status:** Accepted
- **Owners:** Member 2 (CI/CD)

## Context
GitHub Actions handles PR checks (`ruff`, `mypy`, `pytest`, schema sync, Docker builds, Trivy scan). We also need a local continuous delivery pipeline (`Jenkinsfile`) that builds, verifies, and deploys to the `kind` cluster without requiring public internet webhooks into `localhost:8081`.

## Decision
Run Jenkins locally at `http://localhost:8081` using SCM polling (`idea-validator-delivery`) plus a dedicated red-pipeline demonstration job (`idea-validator-delivery-red-demo`) to verify failure gating before rollout.

## Alternatives Considered
- **GitHub webhooks via ngrok/cloudflared tunnel:** Exposes local Jenkins to the public internet and breaks whenever the tunnel URL rotates.
- **GitHub-hosted self-hosted runner:** Adds runner registration/maintenance overhead for a local `kind` target.

## Consequences
- Zero external tunnel dependencies; works behind NAT/firewalls.
- Polling introduces a short trigger delay compared to push webhooks, acceptable for local delivery demos.
