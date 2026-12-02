"""Local embedding based semantic retrieval for memories and code entities.

Sentence Transformers is an optional dependency. Importing the retrieval package
does not download a model; the model is loaded only when requested.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, cast

import numpy as np

from projectmind.retrieval.bm25 import BM25Retriever
from projectmind.retrieval.contracts import CodeEntity, MemoryRecord, RetrievalResult
from projectmind.retrieval.vector_store.qdrant import QdrantVectorStore, VectorDocument


class TextEmbedder(Protocol):
    """Small interface that also allows deterministic test or custom embedders."""

    def encode(self, texts: Sequence[str]) -> np.ndarray: ...


class SentenceTransformerEmbedder:
    """Adapter around a locally cached Sentence Transformers model."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise ImportError(
                "Semantic search needs the optional embedding dependencies. "
                'Install them with: pip install -e ".[embeddings]"'
            ) from exc
        self.model_name = model_name
        self._model = SentenceTransformer(model_name)

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        return np.asarray(
            self._model.encode(list(texts), normalize_embeddings=True, convert_to_numpy=True),
            dtype=np.float32,
        )

    def encode_documents(self, texts: Sequence[str]) -> np.ndarray:
        prefix = "passage: " if "e5-" in self.model_name.lower() else ""
        return self.encode([prefix + text for text in texts])

    def encode_query(self, text: str) -> np.ndarray:
        name = self.model_name.lower()
        if "e5-" in name:
            text = "query: " + text
        elif "bge" in name:
            text = "Represent this sentence for searching relevant passages: " + text
        return self.encode([text])


class SemanticRetriever:
    """Rank project memories and code entities by cosine similarity."""

    def __init__(
        self,
        memories: list[MemoryRecord],
        code_entities: list[CodeEntity],
        embedder: TextEmbedder | None = None,
        model_name: str = "BAAI/bge-small-en-v1.5",
    ) -> None:
        self.memories = memories
        self.code_entities = code_entities
        self._items: list[tuple[str, MemoryRecord | CodeEntity]] = [
            *(("memory", memory) for memory in memories),
            *(("code", entity) for entity in code_entities),
        ]
        self._embedder = embedder or SentenceTransformerEmbedder(model_name)
        self._texts = [self._text_for(kind, item) for kind, item in self._items]
        encode_documents = getattr(self._embedder, "encode_documents", self._embedder.encode)
        self._vectors = (
            self._normalized(encode_documents(self._texts)) if self._texts else np.empty((0, 0))
        )

    @staticmethod
    def _normalized(vectors: np.ndarray) -> np.ndarray:
        matrix = np.asarray(vectors, dtype=np.float32)
        if matrix.ndim != 2:
            raise ValueError("Embedder must return a 2D array (texts x dimensions).")
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        return cast(
            np.ndarray, np.divide(matrix, norms, out=np.zeros_like(matrix), where=norms != 0)
        )

    @staticmethod
    def _text_for(kind: str, item: MemoryRecord | CodeEntity) -> str:
        if kind == "memory":
            memory = item
            return f"{memory.type.value} {memory.content} {memory.source}"  # type: ignore[union-attr]
        entity = item
        return f"{entity.name} {entity.file} {entity.kind} {entity.snippet or ''}"  # type: ignore[union-attr]

    def search(self, query: str, top_k: int = 10) -> list[RetrievalResult]:
        if top_k <= 0 or not query.strip() or not self._items:
            return []
        encode_query = getattr(self._embedder, "encode_query", None)
        encoded = encode_query(query) if encode_query else self._embedder.encode([query])
        query_vector = self._normalized(encoded)
        if query_vector.shape[1] != self._vectors.shape[1]:
            raise ValueError("Query and document embedding dimensions do not match.")
        scores = self._vectors @ query_vector[0]
        ranked = np.argsort(-scores, kind="stable")[:top_k]
        results = []
        for index in ranked:
            kind, item = self._items[int(index)]
            score = float(scores[index])
            item_id = item.id
            results.append(
                RetrievalResult(
                    item_id=item_id,
                    item_type=kind,
                    score=score,
                    bm25_score=0.0,
                    matched_item=item,
                    semantic_score=score,
                )
            )
        return results


class QdrantSemanticRetriever:
    """Synchronize a project corpus to Qdrant and retrieve its semantic matches."""

    def __init__(
        self,
        memories: list[MemoryRecord],
        code_entities: list[CodeEntity],
        vector_store: QdrantVectorStore,
        embedder: TextEmbedder,
    ) -> None:
        self.vector_store = vector_store
        self.embedder = embedder
        self._items: dict[tuple[str, str], MemoryRecord | CodeEntity] = {}
        self._items.update({("memory", memory.id): memory for memory in memories})
        self._items.update({("code", entity.id): entity for entity in code_entities})
        records = [
            (kind, item, SemanticRetriever._text_for(kind, item))
            for (kind, _), item in self._items.items()
        ]
        texts = [text for _, _, text in records]
        encode_documents = getattr(embedder, "encode_documents", embedder.encode)
        vectors = encode_documents(texts) if texts else []
        documents = [
            VectorDocument(
                item_id=item.id,
                item_type=kind,
                text=text,
                vector=vector,
                metadata=(
                    {"name": item.name, "file": item.file, "kind": item.kind}
                    if isinstance(item, CodeEntity)
                    else {"memory_type": item.type.value, "source": item.source}
                ),
            )
            for (kind, item, text), vector in zip(records, vectors, strict=True)
        ]
        self.vector_store.sync(documents)

    def search(self, query: str, top_k: int = 10) -> list[RetrievalResult]:
        if top_k <= 0 or not query.strip():
            return []
        encode_query = getattr(self.embedder, "encode_query", None)
        encoded = encode_query(query) if encode_query else self.embedder.encode([query])
        vector = np.asarray(encoded, dtype=np.float32)
        if vector.ndim != 2 or vector.shape[0] != 1:
            raise ValueError("Embedder must return one query vector with shape (1, dimensions)")
        hits = self.vector_store.search(vector[0].tolist(), limit=top_k)
        results = []
        for hit in hits:
            item = self._items.get((hit.item_type, hit.item_id))
            if item is None:
                continue
            results.append(
                RetrievalResult(
                    item_id=hit.item_id,
                    item_type=hit.item_type,
                    score=hit.score,
                    bm25_score=0.0,
                    matched_item=item,
                    semantic_score=hit.score,
                )
            )
        return results


def hybrid_search(
    query: str,
    memories: list[MemoryRecord],
    code_entities: list[CodeEntity],
    embedder: TextEmbedder,
    top_k: int = 10,
    rrf_k: int = 60,
) -> list[RetrievalResult]:
    """Combine BM25 and semantic rankings with Reciprocal Rank Fusion."""
    if rrf_k < 0:
        raise ValueError("rrf_k must be non-negative")
    lexical = BM25Retriever(memories, code_entities).search(
        query, top_k=max(top_k, len(memories) + len(code_entities))
    )
    semantic = SemanticRetriever(memories, code_entities, embedder=embedder).search(
        query, top_k=max(top_k, len(memories) + len(code_entities))
    )
    by_key: dict[tuple[str, str], RetrievalResult] = {}
    lexical_scores: dict[tuple[str, str], float] = {}
    semantic_scores: dict[tuple[str, str], float] = {}
    fused: dict[tuple[str, str], float] = {}
    for source, ranked in (("lexical", lexical), ("semantic", semantic)):
        for rank, result in enumerate(ranked, start=1):
            key = (result.item_type, result.item_id)
            fused[key] = fused.get(key, 0.0) + 1.0 / (rrf_k + rank)
            by_key[key] = result
            if source == "lexical":
                lexical_scores[key] = result.score
            else:
                semantic_scores[key] = result.semantic_score
    ordered = sorted(fused, key=fused.__getitem__, reverse=True)[:top_k]
    return [
        RetrievalResult(
            item_id=by_key[key].item_id,
            item_type=by_key[key].item_type,
            score=fused[key],
            bm25_score=lexical_scores.get(key, 0.0),
            matched_item=by_key[key].matched_item,
            semantic_score=semantic_scores.get(key, 0.0),
            rrf_score=fused[key],
        )
        for key in ordered
    ]
