"""Embedding and cross-encoder reranking models for M6 Knowledge Base."""

from __future__ import annotations

import json

from collections.abc import Sequence
from typing import Protocol


class QueryEmbedder(Protocol):
    """Protocol for query embedding."""

    def embed_query(self, query: str) -> list[float]: ...


class Reranker(Protocol):
    """Protocol for cross-encoder reranking."""

    def rerank(self, query: str, documents: Sequence[str]) -> list[float]: ...


class FastQueryEmbedder:
    """Lazy-loaded BAAI/bge-small-en-v1.5 query embedder via fastembed."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        self._model_name = model_name
        self._model: object | None = None

    def _get_model(self) -> object:
        if self._model is None:
            from fastembed import TextEmbedding  # type: ignore[import-untyped]

            self._model = TextEmbedding(model_name=self._model_name)
        return self._model

    def embed_query(self, query: str) -> list[float]:
        model = self._get_model()
        vecs = list(model.embed([query]))  # type: ignore[attr-defined]
        return [float(x) for x in vecs[0]]


class FastCrossEncoderReranker:
    """Lazy-loaded Xenova/ms-marco-MiniLM-L-6-v2 cross-encoder reranker via fastembed."""

    def __init__(self, model_name: str = "Xenova/ms-marco-MiniLM-L-6-v2") -> None:
        self._model_name = model_name
        self._model: object | None = None

    def _get_model(self) -> object:
        if self._model is None:
            from fastembed.rerank.cross_encoder import (  # type: ignore[import-untyped]
                TextCrossEncoder,
            )

            self._model = TextCrossEncoder(model_name=self._model_name)
        return self._model

    def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        if not documents:
            return []
        model = self._get_model()
        scores = list(model.rerank(query, list(documents)))  # type: ignore[attr-defined]
        return [float(s) for s in scores]
