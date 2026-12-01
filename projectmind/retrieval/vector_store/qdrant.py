"""Persistent local Qdrant storage for ProjectMind vectors.

The optional qdrant-client dependency is imported only when this store is
constructed. Local point IDs are deterministic UUIDs derived from namespace,
item type, and the source record ID.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5


@dataclass(frozen=True)
class VectorDocument:
    """One source record and its already-computed embedding."""

    item_id: str
    item_type: str
    text: str
    vector: Sequence[float]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VectorSearchHit:
    """A vector match with its original ProjectMind identity and payload."""

    item_id: str
    item_type: str
    text: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


class QdrantVectorStore:
    """Manage a persistent, namespace-scoped Qdrant collection in local mode."""

    def __init__(
        self,
        path: str | Path = ".projectmind/qdrant",
        collection_name: str = "projectmind",
        vector_size: int | None = None,
        namespace: str = "default",
    ) -> None:
        if not collection_name.strip():
            raise ValueError("collection_name cannot be empty")
        if not namespace.strip():
            raise ValueError("namespace cannot be empty")
        if vector_size is not None and vector_size < 1:
            raise ValueError("vector_size must be positive")
        try:
            from qdrant_client import QdrantClient
        except ImportError as exc:
            raise ImportError(
                "Qdrant storage needs its optional dependency. "
                'Install it with: pip install -e ".[qdrant]"'
            ) from exc

        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self.namespace = namespace
        self.vector_size = vector_size
        self._client = QdrantClient(path=str(self.path))
        self._closed = False

    def _models(self) -> Any:
        from qdrant_client import models

        return models

    def _ensure_collection(self, vector_size: int) -> None:
        if vector_size < 1:
            raise ValueError("vector size must be positive")
        if self.vector_size is not None and self.vector_size != vector_size:
            raise ValueError(
                f"Configured vector size {self.vector_size} does not match input size {vector_size}"
            )
        self.vector_size = vector_size
        if not self._client.collection_exists(self.collection_name):
            models = self._models()
            self._client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=vector_size, distance=models.Distance.COSINE
                ),
            )
            return

        info = self._client.get_collection(self.collection_name)
        configured = info.config.params.vectors
        if isinstance(configured, dict):
            raise ValueError("ProjectMind expects a single-vector Qdrant collection")
        existing_size = configured.size
        if existing_size != vector_size:
            raise ValueError(
                f"Collection '{self.collection_name}' has vector size {existing_size}; "
                f"received vectors of size {vector_size}. Rebuild it for the selected model."
            )

    def _point_id(self, item_type: str, item_id: str) -> str:
        return str(uuid5(NAMESPACE_URL, f"projectmind:{self.namespace}:{item_type}:{item_id}"))

    def _point(self, document: VectorDocument) -> Any:
        models = self._models()
        vector = [float(value) for value in document.vector]
        if len(vector) == 0:
            raise ValueError("document vector cannot be empty")
        return models.PointStruct(
            id=self._point_id(document.item_type, document.item_id),
            vector=vector,
            payload={
                "namespace": self.namespace,
                "item_id": document.item_id,
                "item_type": document.item_type,
                "text": document.text,
                "metadata": document.metadata,
            },
        )

    def upsert(self, documents: Iterable[VectorDocument]) -> int:
        """Insert or update documents; the same source identity always overwrites."""
        batch = list(documents)
        if not batch:
            return 0
        sizes = {len(document.vector) for document in batch}
        if len(sizes) != 1:
            raise ValueError("All document vectors must have the same size")
        self._ensure_collection(sizes.pop())
        self._client.upsert(
            collection_name=self.collection_name,
            points=[self._point(document) for document in batch],
            wait=True,
        )
        return len(batch)

    def sync(self, documents: Iterable[VectorDocument], batch_size: int = 256) -> int:
        """Upsert current records and remove stale records in this namespace."""
        batch = list(documents)
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        if batch:
            sizes = {len(document.vector) for document in batch}
            if len(sizes) != 1:
                raise ValueError("All document vectors must have the same size")
            self._ensure_collection(sizes.pop())
        elif not self._client.collection_exists(self.collection_name):
            return 0

        if batch:
            self.upsert(batch)

        current = {(document.item_type, document.item_id) for document in batch}
        models = self._models()
        namespace_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="namespace", match=models.MatchValue(value=self.namespace)
                )
            ]
        )
        offset: Any = None
        stale: list[str] = []
        while True:
            points, offset = self._client.scroll(
                collection_name=self.collection_name,
                scroll_filter=namespace_filter,
                limit=batch_size,
                offset=offset,
                with_payload=["item_id", "item_type"],
                with_vectors=False,
            )
            for point in points:
                payload = point.payload or {}
                key = (payload.get("item_type", ""), payload.get("item_id", ""))
                if key not in current:
                    stale.append(point.id)
            if offset is None:
                break

        for start in range(0, len(stale), batch_size):
            self._client.delete(
                collection_name=self.collection_name,
                points_selector=models.PointIdsList(points=stale[start : start + batch_size]),
                wait=True,
            )
        return len(batch)

    def rebuild(self, documents: Iterable[VectorDocument], batch_size: int = 256) -> int:
        """Replace this namespace's indexed records while preserving other namespaces."""
        return self.sync(documents, batch_size=batch_size)

    def delete(self, item_ids: Sequence[str], item_type: str) -> int:
        """Delete source records by stable external ID and type."""
        if not item_ids or not self._client.collection_exists(self.collection_name):
            return 0
        models = self._models()
        point_ids = [self._point_id(item_type, item_id) for item_id in item_ids]
        self._client.delete(
            collection_name=self.collection_name,
            points_selector=models.PointIdsList(points=point_ids),
            wait=True,
        )
        return len(point_ids)

    def search(self, vector: Sequence[float], limit: int = 10) -> list[VectorSearchHit]:
        """Return nearest records stored in this namespace."""
        if limit < 1:
            return []
        if len(vector) == 0:
            raise ValueError("query vector cannot be empty")
        if not self._client.collection_exists(self.collection_name):
            return []
        self._ensure_collection(len(vector))
        models = self._models()
        query_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="namespace", match=models.MatchValue(value=self.namespace)
                )
            ]
        )
        response = self._client.query_points(
            collection_name=self.collection_name,
            query=[float(value) for value in vector],
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        hits = []
        for point in response.points:
            payload = point.payload or {}
            hits.append(
                VectorSearchHit(
                    item_id=str(payload.get("item_id", "")),
                    item_type=str(payload.get("item_type", "")),
                    text=str(payload.get("text", "")),
                    score=float(point.score),
                    metadata=payload.get("metadata", {}),
                )
            )
        return hits

    def close(self) -> None:
        """Close the embedded Qdrant client and release its local storage lock."""
        if not self._closed:
            self._client.close()
            self._closed = True

    def __enter__(self) -> QdrantVectorStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
