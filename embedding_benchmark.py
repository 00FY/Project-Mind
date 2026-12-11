"""Benchmark local embedding models on a labeled JSON retrieval dataset.

Dataset format: {"documents": [{"id": "...", "text": "..."}],
"queries": [{"query": "...", "relevant_ids": ["..."]}]}
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_MODELS = [
    "sentence-transformers/all-MiniLM-L6-v2",
    "BAAI/bge-small-en-v1.5",
    "intfloat/e5-small-v2",
]


def _metrics(ranked_ids: list[str], relevant_ids: set[str], k: int) -> tuple[float, float]:
    if not relevant_ids:
        return 0.0, 0.0
    top = ranked_ids[:k]
    hits = [1 if item_id in relevant_ids else 0 for item_id in top]
    recall = sum(hits) / len(relevant_ids)
    reciprocal_rank = next((1.0 / rank for rank, hit in enumerate(hits, 1) if hit), 0.0)
    return recall, reciprocal_rank


def benchmark_model(
    model_name: str,
    documents: list[dict[str, str]],
    queries: list[dict[str, Any]],
    k: int = 5,
) -> dict[str, Any]:
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise ImportError(
            'Install benchmark dependencies with: pip install -e ".[embeddings]"'
        ) from exc

    model = SentenceTransformer(model_name)
    doc_texts = [document["text"] for document in documents]
    query_texts = [query["query"] for query in queries]
    started = time.perf_counter()
    model_key = model_name.lower()
    if "e5-" in model_key:
        doc_texts = ["passage: " + text for text in doc_texts]
        query_texts = ["query: " + text for text in query_texts]
    elif "bge" in model_key:
        query_texts = [
            "Represent this sentence for searching relevant passages: " + text
            for text in query_texts
        ]
    doc_vectors = model.encode(doc_texts, normalize_embeddings=True, convert_to_numpy=True)
    query_vectors = model.encode(query_texts, normalize_embeddings=True, convert_to_numpy=True)
    embedding_seconds = time.perf_counter() - started
    search_seconds = 0.0
    recalls, reciprocal_ranks = [], []
    ids = [document["id"] for document in documents]
    for query, vector in zip(queries, query_vectors, strict=True):
        search_started = time.perf_counter()
        scores = np.asarray(doc_vectors) @ np.asarray(vector)
        order = np.argsort(-scores, kind="stable")
        search_seconds += time.perf_counter() - search_started
        ranked_ids = [ids[int(index)] for index in order]
        recall, reciprocal_rank = _metrics(ranked_ids, set(query["relevant_ids"]), k)
        recalls.append(recall)
        reciprocal_ranks.append(reciprocal_rank)

    return {
        "model": model_name,
        "dimensions": int(doc_vectors.shape[1]),
        "documents": len(documents),
        "queries": len(queries),
        f"recall@{k}": float(np.mean(recalls)) if recalls else 0.0,
        "mrr": float(np.mean(reciprocal_ranks)) if reciprocal_ranks else 0.0,
        "embedding_seconds": round(embedding_seconds, 4),
        "mean_search_ms": round(search_seconds * 1000 / max(len(queries), 1), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark local semantic embedding models.")
    parser.add_argument("dataset", type=Path, help="Path to a labeled retrieval JSON file")
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--output", type=Path, help="Optional path for JSON results")
    args = parser.parse_args()
    if args.k < 1:
        parser.error("--k must be at least 1")
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    documents, queries = dataset["documents"], dataset["queries"]
    if not documents or not queries:
        parser.error("Dataset must contain at least one document and one query")
    results = [benchmark_model(name, documents, queries, args.k) for name in args.models]
    results.sort(key=lambda row: (row["mrr"], row[f"recall@{args.k}"]), reverse=True)
    report = {"ranking": "mrr, then recall", "results": results}
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
