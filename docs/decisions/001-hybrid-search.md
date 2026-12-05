# ADR 001: Hybrid Search (pgvector + tsvector + RRF + Cross-Encoder Rerank)

- **Date:** 2026-12-05
- **Status:** Accepted
- **Owners:** Member 2 (M6 Knowledge Base, M6i Ingestion)

## Context
M6 Knowledge Base (`services/kb`) serves grounded `EvidenceItem`s (`card_id#cN`) to M3, M7, M8, M10, and M12 across 1,804 ingested `IdeaCard`s (1,953 chunks) from Hacker News, GitHub, and Product Hunt. Student queries mix conceptual intent ("local-first AI coding workspace for Windows") with exact product or technology names ("Pandoc", "BullMQ", "WebRTC", "WAF"). Relying on dense vector search alone can miss exact identifiers, while PostgreSQL full-text search (`websearch_to_tsquery`) alone uses conjunctive (`AND`) matching that drops results when a long natural-language query includes words not present verbatim in the card.

## Decision
Implement a two-stage hybrid retrieval pipeline in `services/kb`:
1. **Candidate generation (top 50 each):**
   - Dense vector search in `pgvector` using `BAAI/bge-small-en-v1.5` (384-dim cosine distance with HNSW index).
   - Sparse full-text search in PostgreSQL using `tsvector` (`to_tsvector('english', content)` with GIN index) and `ts_rank_cd`.
2. **Fusion:** Combine both ranked lists via Reciprocal Rank Fusion (`RRF`, `k = 60`), keeping the top 50 candidates.
3. **Reranking:** Re-score the top 50 fused candidates with a cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2` via `fastembed`) and return the top `k` `EvidenceItem`s. Repeated identical queries are cached in Redis with TTL.

## Alternatives Considered
- **Vector-only (`pgvector` + `bge-small-en-v1.5`):** Simpler and faster, but misses exact-match prioritization and scored lower on `recall@5` and `MRR`.
- **Keyword-only (`tsvector`):** Zero ML inference cost, but fails on paraphrased or multi-concept student queries.
- **External hosted vector DB (e.g., Pinecone/Qdrant):** Adds operational complexity compared to keeping `pgvector` and `tsvector` inside the existing PostgreSQL instance.

## Measured Evaluation (25 Labeled Student Queries, 1,804 Cards)
Source: [retrieval-baseline.json](file:///d:/idea-validator/eval/results/retrieval-baseline.json)

| Mode | Recall@5 | Recall@10 | MRR |
| --- | ---: | ---: | ---: |
| Keyword-only (`tsvector` OR query) | 0.3533 | 0.5333 | 0.3822 |
| Vector-only (`bge-small-en-v1.5`) | 0.8600 | 0.8800 | 0.8233 |
| **Hybrid (RRF + `ms-marco-MiniLM-L-6-v2`)** | **0.9400** | **0.9600** | **0.9400** |

## Consequences
- Hybrid + cross-encoder rerank improves `recall@5` by **+0.08** (0.86 -> 0.94) and `MRR` by **+0.1167** (0.8233 -> 0.94) over vector-only retrieval.
- `eval/retrieval/test_retrieval_gate.py` enforces `recall@5 >= 0.94` in CI/local verification so retrieval quality cannot silently regress.
- Cross-encoder reranking adds latency on cache misses, mitigated by capping reranking to the top 50 RRF candidates and caching responses in Redis.
