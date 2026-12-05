#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SHA="${IMAGE_SHA:?Set IMAGE_SHA}"
python "$ROOT/scripts/render_k8s_workloads.py"
kubectl kustomize "$ROOT/k8s" | sed "s/IMAGE_SHA/$SHA/g" | kubectl apply -f -
kubectl -n idea-validator wait --for=condition=Ready pod -l app=postgres --timeout=5m
for job in raw-data-seed initial-ingestion model-import; do
  kubectl -n idea-validator wait --for=condition=Complete "job/$job" --timeout=60m
done
kubectl -n idea-validator delete job retrieval-evaluation --ignore-not-found
sed "s/IMAGE_SHA/$SHA/g" "$ROOT/k8s/retrieval-evaluation.yaml" | kubectl apply -f -
kubectl -n idea-validator wait --for=condition=Complete job/retrieval-evaluation --timeout=60m
kubectl -n idea-validator rollout status deployment --all --timeout=15m
kubectl -n idea-validator get pods -o wide
