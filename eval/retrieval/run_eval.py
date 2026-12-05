"""Retrieval evaluation harness comparing vector, keyword, and hybrid+rerank."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from idea_validator_schemas import SearchRequest

from services.kb.src.models_ml import FastCrossEncoderReranker, FastQueryEmbedder
from services.kb.src.repositories.cache_repository import KBCacheRepository
from services.kb.src.repositories.kb_repository import KBRepository
from services.kb.src.services.search_service import SearchMode, SearchService


def compute_metrics(
    ranked_card_ids: list[str], relevant_ids: set[str]
) -> dict[str, float]:
    """Compute recall@5, recall@10, and MRR for a single query."""
    # Deduplicate card_ids while preserving rank order
    deduped: list[str] = []
    seen: set[str] = set()
    for cid in ranked_card_ids:
        if cid not in seen:
            seen.add(cid)
            deduped.append(cid)

    top5 = set(deduped[:5])
    top10 = set(deduped[:10])
    recall_5 = len(top5 & relevant_ids) / len(relevant_ids) if relevant_ids else 0.0
    recall_10 = len(top10 & relevant_ids) / len(relevant_ids) if relevant_ids else 0.0

    mrr = 0.0
    for idx, cid in enumerate(deduped, start=1):
        if cid in relevant_ids:
            mrr = 1.0 / idx
            break
    return {"recall@5": recall_5, "recall@10": recall_10, "mrr": mrr}


def evaluate_mode(
    service: SearchService,
    queries: list[dict[str, Any]],
    mode: SearchMode,
) -> dict[str, Any]:
    """Evaluate a single retrieval mode across all labeled queries."""
    per_query: list[dict[str, Any]] = []
    for q in queries:
        resp = service.search(
            SearchRequest(query=q["query"], top_k=10),
            mode=mode,
            use_cache=False,
        )
        returned_cards = [item.card_id for item in resp.items]
        metrics = compute_metrics(returned_cards, set(q["relevant_card_ids"]))
        per_query.append(
            {
                "id": q["id"],
                "recall@5": round(metrics["recall@5"], 4),
                "recall@10": round(metrics["recall@10"], 4),
                "mrr": round(metrics["mrr"], 4),
                "top_cards": returned_cards[:5],
            }
        )

    n = len(per_query) or 1
    return {
        "recall@5": round(sum(x["recall@5"] for x in per_query) / n, 4),
        "recall@10": round(sum(x["recall@10"] for x in per_query) / n, 4),
        "mrr": round(sum(x["mrr"] for x in per_query) / n, 4),
        "per_query": per_query,
    }


def main() -> None:
    db_url = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/idea_validator",
    )
    queries_path = Path("eval/retrieval/queries.json")
    out_path = Path("eval/results/retrieval-baseline.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    queries = json.loads(queries_path.read_text(encoding="utf-8"))
    repo = KBRepository(db_url)
    cache = KBCacheRepository(redis_url="", ttl_seconds=60)
    embedder = FastQueryEmbedder("BAAI/bge-small-en-v1.5")
    reranker = FastCrossEncoderReranker("Xenova/ms-marco-MiniLM-L-6-v2")
    service = SearchService(repo, cache, embedder, reranker, rrf_k=60, candidate_limit=50)

    modes: dict[str, Any] = {}
    for mode in ("vector", "keyword", "hybrid"):
        modes[mode] = evaluate_mode(service, queries, mode)  # type: ignore[arg-type]

    result = {
        "generated_at": datetime.now(UTC).isoformat(),
        "num_queries": len(queries),
        "embed_model": "BAAI/bge-small-en-v1.5",
        "rerank_model": "Xenova/ms-marco-MiniLM-L-6-v2",
        "modes": {
            m: {
                "recall@5": modes[m]["recall@5"],
                "recall@10": modes[m]["recall@10"],
                "mrr": modes[m]["mrr"],
            }
            for m in ("vector", "keyword", "hybrid")
        },
        "details": modes,
    }
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["modes"], indent=2))


if __name__ == "__main__":
    main()
