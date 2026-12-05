"""Concrete Member 3 implementation of the ContextRetriever interface."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Literal

from projectmind.core.interfaces import (
    CodeChunk,
    ContextRetriever,
    KnowledgeItem,
    ProjectContext,
    ValidationStatus,
)
from projectmind.core.interfaces import (
    ProjectSummary as CoreProjectSummary,
)
from projectmind.core.interfaces import (
    Warning as CoreWarning,
)
from projectmind.retrieval.assembly import assemble_context_package
from projectmind.retrieval.bm25 import BM25Retriever
from projectmind.retrieval.budget import score_candidates, select_within_budget
from projectmind.retrieval.contracts import (
    CodeEntity,
    MemoryRecord,
    MemoryStatus,
    MemoryType,
    RetrievalResult,
)
from projectmind.retrieval.reranking import CandidateReranker
from projectmind.retrieval.semantic import (
    SemanticRetriever,
    SentenceTransformerEmbedder,
    TextEmbedder,
    hybrid_search,
)
from projectmind.retrieval.token_utils import count_tokens

if TYPE_CHECKING:
    from projectmind.core.interfaces import CodeIntelligence, ProjectMemory
    from projectmind.graph.service import GraphifyService


class RetrievalService(ContextRetriever):
    """
    Member 3 implementation of Member 4's ContextRetriever interface.

    Combines CodeIntelligence (Member 1) and ProjectMemory (Member 2) outputs
    using BM25 or optional semantic/hybrid search and utility-per-token budget control.
    """

    def __init__(
        self,
        code_intelligence: CodeIntelligence | None = None,
        project_memory: ProjectMemory | None = None,
        retrieval_mode: Literal["bm25", "semantic", "hybrid"] = "bm25",
        embedder: TextEmbedder | None = None,
        embedding_model: str = "BAAI/bge-small-en-v1.5",
        reranker: CandidateReranker | None = None,
        rerank_candidate_limit: int = 50,
        graph_service: GraphifyService | None = None,
    ) -> None:
        if retrieval_mode not in {"bm25", "semantic", "hybrid"}:
            raise ValueError("retrieval_mode must be 'bm25', 'semantic', or 'hybrid'")
        if rerank_candidate_limit < 1:
            raise ValueError("rerank_candidate_limit must be positive")
        self.code_intelligence = code_intelligence
        self.project_memory = project_memory
        self.retrieval_mode = retrieval_mode
        self.embedder = embedder
        if retrieval_mode != "bm25" and self.embedder is None:
            self.embedder = SentenceTransformerEmbedder(embedding_model)
        self.reranker = reranker
        self.rerank_candidate_limit = rerank_candidate_limit
        self.graph_service = graph_service

    def get_context(
        self,
        task: str,
        token_budget: int = 8000,
        include_code: bool = True,
    ) -> ProjectContext:
        """
        Retrieve minimum-sufficient context for an AI agent to work on a task.
        """
        if token_budget < 0:
            raise ValueError("token_budget cannot be negative")
        memories: list[MemoryRecord] = []
        knowledge_items: list[KnowledgeItem] = []
        if self.project_memory is not None:
            knowledge_items = [
                item
                for item in self.project_memory.search_knowledge(task, limit=20)
                if item.status == ValidationStatus.CURRENT
            ]
            for item in knowledge_items:
                memories.append(
                    MemoryRecord(
                        id=item.id,
                        type=MemoryType.FACT,
                        content=f"{item.title}: {item.content}",
                        source=", ".join(item.evidence) if item.evidence else "",
                        status=MemoryStatus.ACTIVE,
                        importance=item.relevance_score or 0.5,
                        confidence=0.9,
                        freshness=1.0,
                    )
                )

        code_entities: list[CodeEntity] = []
        code_chunks: list[CodeChunk] = []
        graph_chunks: list[CodeChunk] = []
        graph_note = ""
        if include_code and self.code_intelligence is not None:
            code_chunks = self.code_intelligence.get_related_code(task, limit=10)
        if include_code and self.graph_service is not None:
            try:
                graph_chunks = self.graph_service.related_code(task, limit=5)
                graph_note = f" Graphify supplied {len(graph_chunks)} source-grounded candidates."
            except (RuntimeError, OSError, ValueError) as exc:
                logging.getLogger(__name__).warning("Graph retrieval skipped: %s", exc)
                graph_note = f" Graphify skipped: {exc}"
            seen = {(chunk.file_path, chunk.start_line) for chunk in code_chunks}
            graph_chunks = [
                chunk for chunk in graph_chunks if (chunk.file_path, chunk.start_line) not in seen
            ]
            code_chunks.extend(graph_chunks)
        if include_code:
            for chunk in code_chunks:
                code_entities.append(
                    CodeEntity(
                        id=f"{chunk.file_path}:{chunk.start_line}",
                        name=chunk.summary or chunk.file_path,
                        file=chunk.file_path,
                        kind="code_chunk",
                        snippet=chunk.content,
                        importance_score=chunk.relevance_score or 0.8,
                    )
                )

        candidate_limit = self.rerank_candidate_limit if self.reranker else 20
        if self.retrieval_mode == "hybrid":
            assert self.embedder is not None
            candidates = hybrid_search(
                task, memories, code_entities, self.embedder, top_k=candidate_limit
            )
        elif self.retrieval_mode == "semantic":
            assert self.embedder is not None
            candidates = SemanticRetriever(memories, code_entities, embedder=self.embedder).search(
                task, top_k=candidate_limit
            )
        else:
            candidates = BM25Retriever(memories, code_entities).search(task, top_k=candidate_limit)
        if not candidates:
            # The upstream memory/code interfaces may already have ranked
            # relevant items. Preserve those candidates, then still apply the
            # same deduplication and budget selection path below.
            candidates = [
                RetrievalResult(
                    item_id=memory.id,
                    item_type="memory",
                    score=10.0,
                    bm25_score=0.0,
                    matched_item=memory,
                )
                for memory in memories
            ] + [
                RetrievalResult(
                    item_id=entity.id,
                    item_type="code",
                    score=10.0,
                    bm25_score=0.0,
                    matched_item=entity,
                )
                for entity in code_entities
            ]
        # Neighbors may be useful without repeating query words. Keep them
        # eligible for the same deduplication and token-budget selection.
        candidate_ids = {candidate.item_id for candidate in candidates}
        graph_ids = {f"{chunk.file_path}:{chunk.start_line}" for chunk in graph_chunks}
        for entity in code_entities:
            if entity.id in graph_ids and entity.id not in candidate_ids:
                candidates.append(
                    RetrievalResult(
                        item_id=entity.id,
                        item_type="code",
                        score=entity.importance_score * 5,
                        bm25_score=0.0,
                        matched_item=entity,
                    )
                )
        if self.reranker is not None:
            candidates = self.reranker.rerank(task, candidates)

        summary_text = "ProjectMind System"
        core_summary: CoreProjectSummary | None = None
        if self.project_memory is not None:
            try:
                core_summary = self.project_memory.get_project_summary()
                summary_parts = [f"{core_summary.name}: {core_summary.description}"]
                for label, values in (
                    ("Goals", core_summary.goals),
                    ("Technology", core_summary.tech_stack),
                    ("Decisions", core_summary.key_decisions),
                    ("Constraints", core_summary.active_constraints),
                ):
                    if values:
                        summary_parts.append(f"{label}: {'; '.join(values)}")
                summary_text = "\n".join(summary_parts)
            except Exception:
                pass

        warnings = self.get_relevant_warnings(task)
        warning_tokens = sum(
            count_tokens(
                " ".join(
                    (
                        w.severity,
                        w.category,
                        w.message,
                        w.constraint_id,
                        " ".join(w.evidence),
                        w.suggested_action,
                    )
                )
            )
            for w in warnings
        )
        if warning_tokens > token_budget:
            raise ValueError(
                f"Token budget ({token_budget}) is too small for required task warnings "
                f"({warning_tokens} estimated tokens)"
            )
        summary_tokens = count_tokens(summary_text) if summary_text else 0
        if summary_tokens + warning_tokens > token_budget:
            summary_text = ""
            core_summary = None
            summary_tokens = 0

        budgeted = score_candidates(candidates)
        available_tokens = max(0, token_budget - summary_tokens - warning_tokens)
        selected = select_within_budget(budgeted, available_tokens)

        pkg = assemble_context_package(
            query=task,
            selected=selected,
            all_candidates=budgeted,
            token_budget=token_budget,
            project_summary=summary_text,
        )

        selected_knowledge: list[KnowledgeItem] = []
        selected_code: list[CodeChunk] = []

        for b_item in selected:
            if b_item.item_type == "memory":
                m_id = b_item.item_id
                matched = next((k for k in knowledge_items if k.id == m_id), None)
                if matched:
                    selected_knowledge.append(matched)
            elif b_item.item_type == "code":
                c_id = b_item.item_id
                matched_c = next(
                    (c for c in code_chunks if f"{c.file_path}:{c.start_line}" == c_id),
                    None,
                )
                if matched_c:
                    selected_code.append(matched_c)

        calc_tokens = pkg.total_tokens + warning_tokens

        return ProjectContext(
            task=task,
            project_summary=core_summary,
            knowledge_items=selected_knowledge,
            code_chunks=selected_code,
            warnings=warnings,
            token_count=calc_tokens,
            token_budget=token_budget,
            retrieval_notes=(
                f"Retrieval mode: {self.retrieval_mode}. Retrieved "
                f"{len(selected_knowledge)} knowledge items and {len(selected_code)} code chunks "
                f"(considered {pkg.items_considered} items)."
                f"{' Cross-encoder reranking enabled.' if self.reranker else ''}"
                f"{graph_note}"
            ),
        )

    def get_relevant_warnings(self, task: str) -> list[CoreWarning]:
        """Return warnings that may affect the given task."""
        warnings: list[CoreWarning] = []
        task_lower = task.lower()

        if any(
            term in task_lower for term in ["auth", "login", "password", "token", "secret", "oauth"]
        ):
            warnings.append(
                CoreWarning(
                    severity="high",
                    category="security",
                    message="Task touches authentication/security components. Ensure credentials and tokens are not logged or exposed.",
                    constraint_id="SEC-01",
                    suggested_action="Verify secure auth patterns and environment variables.",
                )
            )

        if any(term in task_lower for term in ["db", "database", "sqlite", "query", "sql"]):
            warnings.append(
                CoreWarning(
                    severity="medium",
                    category="architecture",
                    message="Database operations detected. Use parameterization to prevent injection vulnerabilities.",
                    constraint_id="ARCH-02",
                    suggested_action="Review database queries in repository transactions.",
                )
            )

        if self.project_memory is not None:
            for item in self.project_memory.search_knowledge(task, limit=20):
                if item.status in {ValidationStatus.STALE, ValidationStatus.CONTRADICTED}:
                    warnings.append(
                        CoreWarning(
                            severity="high",
                            category="memory",
                            constraint_id=item.id,
                            message=f"Relevant memory {item.id} is {item.status.value}; verify before relying on it.",
                            evidence=item.evidence,
                            suggested_action="Review the memory and supporting evidence.",
                        )
                    )
            summary = self.project_memory.get_project_summary()
            terms = {term for term in task_lower.split() if len(term) > 3}
            for constraint in summary.active_constraints:
                if any(term in constraint.lower() for term in terms):
                    warnings.append(
                        CoreWarning(
                            severity="medium",
                            category="constraint",
                            message=constraint,
                            suggested_action="Respect this stored project constraint.",
                        )
                    )
        return warnings

    def estimate_tokens(self, context: ProjectContext) -> int:
        """Estimate the token count for the given context package."""
        total = 0
        if context.project_summary:
            total += count_tokens(context.project_summary.description)
        for k in context.knowledge_items:
            total += count_tokens(k.content)
        for c in context.code_chunks:
            total += count_tokens(c.content)
        return total
