#!/usr/bin/env bash
set -euo pipefail

TAG="${1:-kb-snapshot-$(date -u +%Y%m%d)}"
SNAPSHOT_PATH="${2:-data/snapshot/cards.jsonl}"

if [[ ! -f "$SNAPSHOT_PATH" ]]; then
  echo "Snapshot not found at $SNAPSHOT_PATH. Run ingestion first." >&2
  exit 1
fi

if gh release view "$TAG" >/dev/null 2>&1; then
  gh release upload "$TAG" "$SNAPSHOT_PATH" --clobber
else
  gh release create "$TAG" "$SNAPSHOT_PATH" \
    --title "KB Snapshot $TAG" \
    --notes "Automated IdeaCard snapshot export from M6i ingestion."
fi
