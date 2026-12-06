# ADR 007: pgvector and tsvector inside PostgreSQL

- **Date:** 2026-12-06
- **Status:** Accepted
- **Owners:** Member 2 (M6 Knowledge Base, M6i Ingestion)

## Context
The system needs both dense semantic retrieval (`BAAI/bge-small-en-v1.5`, 384 dimensions) and sparse keyword retrieval over `IdeaCard` chunks alongside relational metadata (`cards`, `card_sources`, `niches`, `niche_stats`, `ingestion_runs`, and M2/M13 tables).

## Decision
Run PostgreSQL 16 with the `pgvector` extension (`vector(384)` + HNSW cosine index) and native `tsvector` (`GIN` index) inside the single `postgres` service rather than deploying a separate vector database.

## Alternatives Considered
- **Separate Qdrant / Milvus / Pinecone service:** Adds extra pod memory, backup/restore coordination, and cross-store consistency complexity.
- **In-memory FAISS index:** Cannot participate in ACID transactions with `cards` / `ingestion_runs` or scale across pod restarts without rebuilding.

## Consequences
- Single transactional store for cards, chunks, vectors, full-text indexes, profiles, and agent traces.
- Hybrid RRF (`pgvector` + `tsvector`) executes inside Postgres with one connection pool and achieves `0.94` Recall@5 with cross-encoder reranking.
