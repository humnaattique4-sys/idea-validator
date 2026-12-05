"""Embedding wrapper using BAAI/bge-small-en-v1.5 (384-dim) via fastembed."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from typing import Protocol


class Embedder(Protocol):
    """Protocol for text embedders returning fixed-dim float vectors."""

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class FastEmbedder:
    """ONNX-backed BAAI/bge-small-en-v1.5 embedder (384-dim, normalized)."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        from fastembed import TextEmbedding  # type: ignore[import-untyped]

        self._model = TextEmbedding(model_name=model_name)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = list(self._model.embed(list(texts)))
        return [[float(x) for x in vec] for vec in vectors]


class DeterministicHashEmbedder:
    """Offline deterministic 384-dim embedder for fast unit tests without model downloads."""

    def __init__(self, dim: int = 384) -> None:
        self._dim = dim

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        results: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self._dim
            for token in text.lower().split():
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:4], "big") % self._dim
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            results.append([v / norm for v in vec])
        return results
