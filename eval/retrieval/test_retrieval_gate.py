"""Pytest regression gate: fails if hybrid recall@5 drops below baseline."""

from __future__ import annotations

import json
import os
from pathlib import Path

from eval.retrieval.run_eval import compute_metrics, evaluate_mode
from services.kb.src.models_ml import FastCrossEncoderReranker, FastQueryEmbedder
from services.kb.src.repositories.cache_repository import KBCacheRepository
from services.kb.src.repositories.kb_repository import KBRepository
from services.kb.src.services.search_service import SearchService


def test_compute_metrics_unit() -> None:
    m = compute_metrics(["c2", "c1", "c3"], {"c1", "c4"})
    assert m["recall@5"] == 0.5
    assert m["recall@10"] == 0.5
    assert m["mrr"] == 0.5


def test_hybrid_recall_at_5_meets_baseline() -> None:
    baseline_path = Path("eval/results/retrieval-baseline.json")
    queries_path = Path("eval/retrieval/queries.json")
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    queries = json.loads(queries_path.read_text(encoding="utf-8"))

    db_url = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/idea_validator",
    )
    repo = KBRepository(db_url)
    repo.ping()

    service = SearchService(
        repo,
        KBCacheRepository(redis_url="", ttl_seconds=60),
        FastQueryEmbedder("BAAI/bge-small-en-v1.5"),
        FastCrossEncoderReranker("Xenova/ms-marco-MiniLM-L-6-v2"),
        rrf_k=60,
        candidate_limit=50,
    )
    current = evaluate_mode(service, queries, "hybrid")
    expected_recall_5 = float(baseline["modes"]["hybrid"]["recall@5"])
    assert current["recall@5"] >= expected_recall_5, (
        f"Hybrid recall@5 regressed: {current['recall@5']} < baseline {expected_recall_5}"
    )
