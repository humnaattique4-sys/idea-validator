#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/tools/tmp"
export TMPDIR="$ROOT/tools/tmp" TMP="$ROOT/tools/tmp" TEMP="$ROOT/tools/tmp"
SHA="${IMAGE_SHA:?Set IMAGE_SHA}"
IMAGE_NAMES=()
while IFS='|' read -r name dockerfile; do
  IMAGE_NAMES+=("$name")
  docker build -f "$ROOT/$dockerfile" -t "idea-validator/$name:$SHA" "$ROOT"
  "$ROOT/tools/kind.exe" load docker-image "idea-validator/$name:$SHA" --name idea-validator
done <<'IMAGES'
gateway|services/gateway/Dockerfile
ui|services/ui/Dockerfile
profile|services/profile/Dockerfile
orchestrator|services/orchestrator/Dockerfile
tools|services/tools/Dockerfile
scouts|services/scouts/Dockerfile
kb|services/kb/Dockerfile
analyst|services/analyst/Dockerfile
ideation|services/ideation/Dockerfile
validators|services/validators/Dockerfile
model-server|services/scorer/Dockerfile
verdict|services/verdict/Dockerfile
critic|services/critic/Dockerfile
agentops|services/agentops/Dockerfile
ingestion|jobs/ingestion/Dockerfile
finetune-jobs|jobs/finetune/Dockerfile
IMAGES
for name in "${IMAGE_NAMES[@]}"; do
  while IFS= read -r tag; do
    if [[ "$tag" != "$SHA" && "$tag" != "<none>" ]]; then
      docker image rm "idea-validator/$name:$tag"
    fi
  done < <(docker image ls --format '{{.Tag}}' "idea-validator/$name")
done
for image in docker.io/pgvector/pgvector:pg16 docker.io/library/redis:7-alpine; do
  while IFS= read -r node; do
    echo "Pulling $image into $node"
    if ! docker exec "$node" ctr --namespace=k8s.io images pull --platform linux/amd64 "$image" >"$ROOT/tools/tmp/containerd-pull.log" 2>&1; then
      cat "$ROOT/tools/tmp/containerd-pull.log"
      exit 1
    fi
  done < <("$ROOT/tools/kind.exe" get nodes --name idea-validator)
done
