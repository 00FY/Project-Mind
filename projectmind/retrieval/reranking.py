"""Optional CrossEncoder reranking for retrieved ProjectMind candidates."""

from __future__ import annotations

import math
from typing import Protocol

import numpy as np

from projectmind.retrieval.contracts import RetrievalResult


class CandidateReranker(Protocol):
    """Interface for rerankers accepted by RetrievalService."""

    def rerank(self, query: str, candidates: list[RetrievalResult]) -> list[RetrievalResult]: ...


class CrossEncoderReranker:
    """Score each query-candidate pair and return results in relevance order."""

    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L6-v2",
        batch_size: int = 16,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:
            raise ImportError(
                "Cross-encoder reranking needs the optional embedding dependencies. "
                'Install them with: pip install -e ".[embeddings]"'
            ) from exc
        self.model_name = model_name
        self.batch_size = batch_size
        self._model = CrossEncoder(model_name)

    @staticmethod
    def _candidate_text(result: RetrievalResult) -> str:
        item = result.matched_item
        parts = [
            str(getattr(item, "name", "")),
            str(getattr(item, "file", "")),
            str(getattr(item, "content", "")),
            str(getattr(item, "source", "")),
            str(getattr(item, "snippet", "") or ""),
        ]
        item_type = getattr(getattr(item, "type", ""), "value", getattr(item, "type", ""))
        parts.insert(0, str(item_type))
        return "\n".join(part for part in parts if part)

    @staticmethod
    def _probability(score: float) -> float:
        if not math.isfinite(score):
            raise ValueError("Cross-encoder returned a non-finite score")
        # MS MARCO cross-encoders return logits. Sigmoid preserves their ranking
        # while providing a bounded relevance value to the token budget scorer.
        return 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, score))))

    def rerank(self, query: str, candidates: list[RetrievalResult]) -> list[RetrievalResult]:
        if not candidates:
            return []
        pairs = [(query, self._candidate_text(candidate)) for candidate in candidates]
        scores = np.asarray(
            self._model.predict(
                pairs,
                batch_size=self.batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
            ),
            dtype=np.float32,
        )
        if scores.size == 0 or scores.size % len(candidates) != 0:
            raise ValueError("Cross-encoder returned a score array with an unexpected shape")
        scores = scores.reshape(len(candidates), -1)[:, -1]
        ranked = sorted(enumerate(candidates), key=lambda pair: (-float(scores[pair[0]]), pair[0]))
        output = []
        for index, candidate in ranked:
            raw_score = float(scores[index])
            output.append(
                RetrievalResult(
                    item_id=candidate.item_id,
                    item_type=candidate.item_type,
                    score=self._probability(raw_score),
                    bm25_score=candidate.bm25_score,
                    matched_item=candidate.matched_item,
                    semantic_score=candidate.semantic_score,
                    rrf_score=candidate.rrf_score,
                    rerank_score=raw_score,
                )
            )
        return output
