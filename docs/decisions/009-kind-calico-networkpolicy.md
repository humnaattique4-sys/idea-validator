# ADR 009: kind Cluster with Calico NetworkPolicies

- **Date:** 2026-12-06
- **Status:** Accepted
- **Owners:** Member 2 (Platform / Kubernetes)

## Context
The project requires reproducible local Kubernetes deployment with default-deny network isolation and explicit service-to-service allow-lists, plus controlled egress for M5 (`tools`) and hosted LLM providers (`Groq`).

## Decision
Use a multi-node `kind` cluster (`idea-validator-control-plane` + `idea-validator-worker`) with Calico CNI enforcing `NetworkPolicy` resources in `k8s/networkpolicies.yaml` (default-deny ingress/egress, explicit DNS/Postgres/Redis/service rules, and TCP 443 egress for `tools` and hosted-LLM callers).

## Alternatives Considered
- **kind default `kindnet` CNI:** Does not enforce Kubernetes `NetworkPolicy` objects.
- **Docker Desktop built-in single-node k8s:** Less reproducible multi-node scheduling and CNI control across team machines.

## Consequences
- `NetworkPolicy` rules are genuinely enforced; missing egress rules (e.g., `hosted-llm-egress` TCP 443 for `model-server`, `validators`, `ideation`, `critic`) fail fast instead of silently passing.
- `ingress-nginx-controller` runs with `<pending>` LoadBalancer IP in `kind`, so local browser access uses `kubectl port-forward` (`3000:8080` for UI, `8001:8000` for Gateway).
