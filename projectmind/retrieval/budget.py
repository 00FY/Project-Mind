"""
Phase 8 — Budget Controller.

Greedy utility-per-token density selection within a token budget.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from projectmind.retrieval.contracts import CodeEntity, MemoryRecord, RetrievalResult
from projectmind.retrieval.token_utils import count_tokens


@dataclass
class BudgetedItem:
    item_id: str
    item_type: str
    utility: float
    tokens: int
    matched_item: object
    source_ids: tuple[str, ...] = ()
    score: float = 0.0
    bm25_score: float = 0.0
    semantic_score: float = 0.0
    rrf_score: float | None = None
    rerank_score: float | None = None


def _content_text(item_type: str, item: object) -> str:
    if item_type == "memory":
        m: MemoryRecord = item  # type: ignore[assignment]
        return " ".join(
            str(value)
            for value in (
                getattr(m, "content", str(m)),
                getattr(m, "source", ""),
                getattr(getattr(m, "status", "active"), "value", "active"),
            )
            if value
        )
    c: CodeEntity = item  # type: ignore[assignment]
    return " ".join(
        str(value)
        for value in (
            getattr(c, "name", ""),
            getattr(c, "file", ""),
            getattr(c, "kind", ""),
            getattr(c, "snippet", None),
        )
        if value
    )


def _importance_confidence_freshness(item_type: str, item: object) -> tuple[float, float, float]:
    if item_type == "memory":
        m: MemoryRecord = item  # type: ignore[assignment]
        imp = getattr(m, "importance", getattr(m, "relevance_score", 0.5))
        conf = getattr(m, "confidence", 0.5)
        fresh = getattr(m, "freshness", 1.0)
        return imp, conf, fresh
    c: CodeEntity = item  # type: ignore[assignment]
    imp = getattr(c, "importance_score", 0.5)
    return imp, 1.0, 1.0


def score_candidates(results: list[RetrievalResult]) -> list[BudgetedItem]:
    """Deduplicate exact repeated records, then assign utility and token cost."""
    items: list[BudgetedItem] = []
    unique: dict[tuple[str, str, str], RetrievalResult] = {}
    sources: dict[tuple[str, str, str], list[str]] = {}
    for result in results:
        item = result.matched_item
        if result.item_type == "memory":
            item_type = getattr(getattr(item, "type", "fact"), "value", "fact")
            text = getattr(item, "content", str(item))
            identity = ("memory", str(item_type), text)
        else:
            text = getattr(item, "snippet", None) or getattr(item, "name", str(item))
            identity = (
                "code",
                str(getattr(item, "file", "")),
                f"{getattr(item, 'kind', '')}:{text}",
            )
        identity = (identity[0], identity[1], re.sub(r"\s+", " ", identity[2]).strip().casefold())
        sources.setdefault(identity, []).extend(result.source_ids or (result.item_id,))
        current = unique.get(identity)
        if current is None or result.score > current.score:
            unique[identity] = result

    for identity, r in unique.items():
        importance, confidence, freshness = _importance_confidence_freshness(
            r.item_type, r.matched_item
        )
        if r.rerank_score is not None:
            relevance = min(1.0, max(0.0, r.score))
        else:
            relevance = min(1.0, r.score / 10.0) if r.score > 0 else 0.0
        utility = relevance * importance * confidence * freshness
        text = _content_text(r.item_type, r.matched_item)
        source_ids = tuple(dict.fromkeys(sources[identity]))
        # Reserve tokens for the structured IDs, source references, and score
        # metadata emitted by the context assembler.
        metadata_tokens = 18 + count_tokens(r.item_id)
        metadata_tokens += sum(count_tokens(source_id) for source_id in source_ids)
        items.append(
            BudgetedItem(
                item_id=r.item_id,
                item_type=r.item_type,
                utility=utility,
                tokens=count_tokens(text) + metadata_tokens,
                matched_item=r.matched_item,
                source_ids=source_ids,
                score=r.score,
                bm25_score=r.bm25_score,
                semantic_score=r.semantic_score,
                rrf_score=r.rrf_score,
                rerank_score=r.rerank_score,
            )
        )
    return items


def select_within_budget(items: list[BudgetedItem], token_budget: int) -> list[BudgetedItem]:
    """
    Greedy selection by utility-per-token density, respecting the budget.
    Ties broken by raw utility (prefer higher-value items when density is equal).
    """
    ranked = sorted(
        items,
        key=lambda it: (it.utility / max(it.tokens, 1), it.utility),
        reverse=True,
    )

    selected: list[BudgetedItem] = []
    remaining = token_budget
    for it in ranked:
        if it.tokens <= remaining:
            selected.append(it)
            remaining -= it.tokens
    return selected
