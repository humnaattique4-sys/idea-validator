#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/tools/tmp"
export TMPDIR="$ROOT/tools/tmp" TMP="$ROOT/tools/tmp" TEMP="$ROOT/tools/tmp"
SHA="${IMAGE_SHA:?Set IMAGE_SHA}"
while IFS='|' read -r name dockerfile; do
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
for image in pgvector/pgvector:pg16 redis:7-alpine; do
  "$ROOT/tools/kind.exe" load docker-image "$image" --name idea-validator
done
