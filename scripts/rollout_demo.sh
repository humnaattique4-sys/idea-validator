#!/usr/bin/env bash
set -euo pipefail
kubectl -n idea-validator set image deployment/gateway gateway=idea-validator/gateway:bad-phase6-tag
if kubectl -n idea-validator rollout status deployment/gateway --timeout=30s; then
  echo "Unexpected success for bad image"; exit 1
else
  echo "Expected rollout failure observed."
fi
kubectl -n idea-validator rollout undo deployment/gateway
kubectl -n idea-validator rollout status deployment/gateway --timeout=5m
echo "Rollback recovered successfully."
