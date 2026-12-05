"""Configuration for M6i ingestion, snapshot export, and drift reporting."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class IngestionConfig:
    """Runtime settings loaded from environment variables."""

    database_url: str
    raw_data_dir: Path
    snapshot_path: Path
    finetune_path: Path
    drift_dir: Path
    embed_model: str
    embed_dim: int
    chunk_words: int
    chunk_overlap_words: int
    batch_size: int


def get_ingestion_config() -> IngestionConfig:
    """Build IngestionConfig from environment with sensible local defaults."""
    return IngestionConfig(
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://postgres:postgres@localhost:5432/idea_validator",
        ),
        raw_data_dir=Path(os.getenv("RAW_DATA_DIR", "data/raw")),
        snapshot_path=Path(os.getenv("SNAPSHOT_PATH", "data/snapshot/cards.jsonl")),
        finetune_path=Path(os.getenv("FINETUNE_PATH", "data/snapshot/finetune_cards.jsonl")),
        drift_dir=Path(os.getenv("DRIFT_RESULTS_DIR", "eval/results")),
        embed_model=os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5"),
        embed_dim=int(os.getenv("EMBED_DIM", "384")),
        chunk_words=int(os.getenv("CHUNK_WORDS", "180")),
        chunk_overlap_words=int(os.getenv("CHUNK_OVERLAP_WORDS", "30")),
        batch_size=int(os.getenv("INGEST_BATCH_SIZE", "64")),
    )
