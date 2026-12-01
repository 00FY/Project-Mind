"""Compare BM25, semantic, hybrid, and optional reranked retrieval offline."""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

from projectmind.retrieval.bm25 import BM25Retriever
from projectmind.retrieval.budget import score_candidates, select_within_budget
from projectmind.retrieval.contracts import MemoryRecord, MemoryType, RetrievalResult
from projectmind.retrieval.reranking import CrossEncoderReranker
from projectmind.retrieval.semantic import SemanticRetriever, SentenceTransformerEmbedder
from projectmind.retrieval.token_utils import count_tokens


def precision_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int) -> float:
    return sum(item_id in relevant_ids for item_id in ranked_ids[:k]) / k if k > 0 else 0.0


def recall_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int) -> float:
    if k <= 0 or not relevant_ids:
        return 0.0
    return sum(item_id in relevant_ids for item_id in ranked_ids[:k]) / len(relevant_ids)


def reciprocal_rank(ranked_ids: list[str], relevant_ids: set[str]) -> float:
    return next(
        (1.0 / rank for rank, item_id in enumerate(ranked_ids, start=1) if item_id in relevant_ids),
        0.0,
    )


def ndcg_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int) -> float:
    if k <= 0 or not relevant_ids:
        return 0.0
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, item_id in enumerate(ranked_ids[:k], start=1)
        if item_id in relevant_ids
    )
    ideal_hits = min(k, len(relevant_ids))
    ideal_dcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return dcg / ideal_dcg if ideal_dcg else 0.0


def _fuse_rankings(
    lexical: list[RetrievalResult], semantic: list[RetrievalResult], rrf_k: int = 60
) -> list[RetrievalResult]:
    fused: dict[tuple[str, str], float] = {}
    candidates: dict[tuple[str, str], RetrievalResult] = {}
    bm25_scores: dict[tuple[str, str], float] = {}
    semantic_scores: dict[tuple[str, str], float] = {}
    for kind, results in (("bm25", lexical), ("semantic", semantic)):
        for rank, result in enumerate(results, start=1):
            key = result.item_type, result.item_id
            fused[key] = fused.get(key, 0.0) + 1.0 / (rrf_k + rank)
            candidates[key] = result
            (bm25_scores if kind == "bm25" else semantic_scores)[key] = result.score
    ordered = sorted(fused, key=fused.__getitem__, reverse=True)
    return [
        RetrievalResult(
            item_id=candidates[key].item_id,
            item_type=candidates[key].item_type,
            score=fused[key],
            bm25_score=bm25_scores.get(key, 0.0),
            matched_item=candidates[key].matched_item,
            semantic_score=semantic_scores.get(key, 0.0),
            rrf_score=fused[key],
        )
        for key in ordered
    ]


def _evaluate_ranking(
    ranked: list[RetrievalResult],
    relevant_ids: set[str],
    k: int,
    token_budget: int,
    full_context_tokens: int,
    latency_ms: float,
) -> dict[str, float | int]:
    ranked_ids = [result.item_id for result in ranked]
    selected = select_within_budget(score_candidates(ranked), token_budget)
    selected_tokens = sum(item.tokens for item in selected)
    reduction = (
        100.0 * (full_context_tokens - selected_tokens) / full_context_tokens
        if full_context_tokens
        else 0.0
    )
    return {
        f"precision@{k}": precision_at_k(ranked_ids, relevant_ids, k),
        f"recall@{k}": recall_at_k(ranked_ids, relevant_ids, k),
        "mrr": reciprocal_rank(ranked_ids, relevant_ids),
        f"ndcg@{k}": ndcg_at_k(ranked_ids, relevant_ids, k),
        "mean_latency_ms": latency_ms,
        "mean_context_tokens": selected_tokens,
        "token_reduction_percent": reduction,
    }


def benchmark(
    dataset: dict[str, Any],
    model_name: str,
    k: int = 5,
    token_budget: int = 8000,
    reranker_model: str | None = None,
) -> dict[str, Any]:
    documents = dataset["documents"]
    queries = dataset["queries"]
    if not documents or not queries:
        raise ValueError("Dataset must include at least one document and one query")
    doc_ids = [str(document["id"]) for document in documents]
    if len(set(doc_ids)) != len(doc_ids):
        raise ValueError("Document IDs must be unique")
    known_ids = set(doc_ids)
    for query in queries:
        unknown = set(query["relevant_ids"]) - known_ids
        if unknown:
            raise ValueError(f"Query references unknown document IDs: {sorted(unknown)}")

    memories = [
        MemoryRecord(id=doc_ids[i], type=MemoryType.FACT, content=document["text"])
        for i, document in enumerate(documents)
    ]
    bm25 = BM25Retriever(memories, [])
    embedder = SentenceTransformerEmbedder(model_name)
    semantic = SemanticRetriever(memories, [], embedder=embedder)
    reranker = CrossEncoderReranker(reranker_model) if reranker_model else None
    full_context_tokens = sum(count_tokens(document["text"]) for document in documents)
    metrics: dict[str, list[dict[str, float | int]]] = {
        "bm25": [],
        "semantic": [],
        "hybrid_rrf": [],
    }
    if reranker:
        metrics["hybrid_rrf_reranked"] = []

    warm_query = queries[0]["query"]
    bm25_warm = bm25.search(warm_query, top_k=len(memories))
    semantic_warm = semantic.search(warm_query, top_k=len(memories))
    if reranker:
        reranker.rerank(warm_query, _fuse_rankings(bm25_warm, semantic_warm))

    for query_case in queries:
        query_text = query_case["query"]
        relevant = set(query_case["relevant_ids"])
        started = time.perf_counter()
        bm25_results = bm25.search(query_text, top_k=len(memories))
        bm25_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        semantic_results = semantic.search(query_text, top_k=len(memories))
        semantic_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        hybrid_results = _fuse_rankings(bm25_results, semantic_results)
        hybrid_ms = (time.perf_counter() - started) * 1000

        rankings = {
            "bm25": (bm25_results, bm25_ms),
            "semantic": (semantic_results, semantic_ms),
            "hybrid_rrf": (hybrid_results, bm25_ms + semantic_ms + hybrid_ms),
        }
        if reranker:
            started = time.perf_counter()
            reranked = reranker.rerank(query_text, hybrid_results)
            rerank_ms = (time.perf_counter() - started) * 1000
            rankings["hybrid_rrf_reranked"] = (
                reranked,
                bm25_ms + semantic_ms + hybrid_ms + rerank_ms,
            )

        for method, (ranking, latency_ms) in rankings.items():
            metrics[method].append(
                _evaluate_ranking(
                    ranking,
                    relevant,
                    k,
                    token_budget,
                    full_context_tokens,
                    latency_ms,
                )
            )

    averaged = {
        method: {key: round(sum(float(row[key]) for row in rows) / len(rows), 4) for key in rows[0]}
        for method, rows in metrics.items()
    }
    baseline = averaged["bm25"]
    deltas = {
        method: {
            metric: round(float(values[metric]) - float(baseline[metric]), 4)
            for metric in (f"precision@{k}", f"recall@{k}", "mrr", f"ndcg@{k}")
        }
        for method, values in averaged.items()
        if method != "bm25"
    }
    return {
        "model": model_name,
        "queries": len(queries),
        "documents": len(documents),
        "k": k,
        "token_budget": token_budget,
        "baseline": "bm25",
        "metrics": averaged,
        "quality_delta_vs_bm25": deltas,
        "answer_quality": "not measured; requires evaluating generated answers",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate ProjectMind retrieval against BM25.")
    parser.add_argument("dataset", type=Path, help="Labeled retrieval JSON dataset")
    parser.add_argument("--model", default="BAAI/bge-small-en-v1.5")
    parser.add_argument("--reranker", help="Optional CrossEncoder model name")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--token-budget", type=int, default=8000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.k < 1 or args.token_budget < 0:
        parser.error("--k must be positive and --token-budget cannot be negative")
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    report = benchmark(dataset, args.model, args.k, args.token_budget, args.reranker)
    rendered = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
