#!/usr/bin/env bash
set -euo pipefail
kubectl -n idea-validator get pods -o wide
kubectl -n idea-validator rollout status deployment --all --timeout=15m
kubectl -n idea-validator rollout status statefulset --all --timeout=10m
for service in gateway profile orchestrator tools kb analyst ideation validators model-server verdict critic agentops; do
  kubectl -n idea-validator exec deployment/gateway -- python -c "import urllib.request; urllib.request.urlopen('http://${service}:8000/ready', timeout=8)"
  echo "PASS /ready: ${service}"
done
curl -fsS http://localhost:8080/ >/dev/null
curl -fsS http://localhost:8080/api/ready >/dev/null
echo "Cluster readiness and gateway ingress passed."
