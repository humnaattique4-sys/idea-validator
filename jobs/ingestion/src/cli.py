"""CLI entrypoint for M6i ingestion, snapshot export, fine-tuning export, and drift report."""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

from jobs.ingestion.src.config import get_ingestion_config
from jobs.ingestion.src.db import ensure_schema, get_engine, ingest_records
from jobs.ingestion.src.dedupe import (
    NormalizedRecord,
    deduplicate_records,
    raw_item_to_record,
)
from jobs.ingestion.src.drift import generate_drift_report
from jobs.ingestion.src.embedder import (
    DeterministicHashEmbedder,
    Embedder,
    FastEmbedder,
)
from jobs.ingestion.src.snapshot import export_cards_snapshot, export_finetune_cards


def load_raw_items(raw_dir: Path) -> list[dict[str, Any]]:
    """Read all items.jsonl files under raw_dir/<source>/items.jsonl."""
    items: list[dict[str, Any]] = []
    if not raw_dir.exists():
        return items
    for path in sorted(raw_dir.glob("*/items.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return items


def run_pipeline(
    *,
    skip_snapshot: bool = False,
    skip_drift: bool = False,
    use_hash_embedder: bool = False,
) -> dict[str, Any]:
    """Run full idempotent M6i ingestion pipeline and return summary metrics."""
    cfg = get_ingestion_config()
    engine = get_engine(cfg.database_url)
    ensure_schema(engine, embed_dim=cfg.embed_dim)

    raw_items = load_raw_items(cfg.raw_data_dir)
    parsed: list[NormalizedRecord] = []
    invalid_count = 0
    for item in raw_items:
        rec = raw_item_to_record(item)
        if rec is None:
            invalid_count += 1
        else:
            parsed.append(rec)

    unique_records, batch_dropped = deduplicate_records(parsed)
    embedder: Embedder = (
        DeterministicHashEmbedder(cfg.embed_dim)
        if use_hash_embedder
        else FastEmbedder(cfg.embed_model)
    )
    run_id = f"ingest_{uuid.uuid4().hex[:8]}"
    source_stats = ingest_records(
        engine,
        unique_records,
        embedder,
        run_id=run_id,
        chunk_words=cfg.chunk_words,
        chunk_overlap_words=cfg.chunk_overlap_words,
        batch_size=cfg.batch_size,
    )

    snapshot_count = 0
    finetune_count = 0
    if not skip_snapshot:
        snapshot_count = export_cards_snapshot(engine, cfg.snapshot_path)
        finetune_count = export_finetune_cards(engine, cfg.finetune_path)

    drift_json = ""
    drift_md = ""
    if not skip_drift:
        jpath, mpath, _ = generate_drift_report(engine, cfg.drift_dir)
        drift_json = str(jpath)
        drift_md = str(mpath)

    return {
        "run_id": run_id,
        "raw_items_read": len(raw_items),
        "invalid_items": invalid_count,
        "batch_dedupe_dropped": batch_dropped,
        "source_stats": source_stats,
        "snapshot_path": str(cfg.snapshot_path) if not skip_snapshot else None,
        "snapshot_count": snapshot_count,
        "finetune_path": str(cfg.finetune_path) if not skip_snapshot else None,
        "finetune_count": finetune_count,
        "drift_json": drift_json,
        "drift_md": drift_md,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="M6i idempotent KB ingestion pipeline")
    parser.add_argument("--skip-snapshot", action="store_true")
    parser.add_argument("--skip-drift", action="store_true")
    parser.add_argument("--hash-embedder", action="store_true")
    args = parser.parse_args()

    result = run_pipeline(
        skip_snapshot=args.skip_snapshot,
        skip_drift=args.skip_drift,
        use_hash_embedder=args.hash_embedder,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
