"""Idempotently expose scorer weights in the shared model volume when supplied."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def main() -> int:
    source = Path(os.getenv("MODEL_ARTIFACT_PATH", "/incoming/scorer-lora"))
    target = Path(os.getenv("SCORER_MODEL_PATH", "/models/scorer-lora"))
    if not source.exists():
        print(
            "No scorer artifact is mounted; model import is a no-op and the scorer "
            "remains configured for hosted fallback.",
            flush=True,
        )
        return 0
    if target.exists():
        print(f"Scorer artifact already imported at {target}; leaving it unchanged.", flush=True)
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target)
    else:
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target / source.name)
    print(f"Imported scorer artifact from {source} to {target}.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
