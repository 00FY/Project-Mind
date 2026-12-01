"""ProjectMind Context & Retrieval Module (Member 3)."""

from projectmind.retrieval.assembly import assemble_context_package
from projectmind.retrieval.bm25 import BM25Retriever
from projectmind.retrieval.budget import BudgetedItem, score_candidates, select_within_budget
from projectmind.retrieval.contracts import (
    CodeEntity,
    ContextPackage,
    MemoryRecord,
    RetrievalResult,
)
from projectmind.retrieval.reranking import CandidateReranker, CrossEncoderReranker
from projectmind.retrieval.semantic import (
    QdrantSemanticRetriever,
    SemanticRetriever,
    SentenceTransformerEmbedder,
    hybrid_search,
)
from projectmind.retrieval.service import RetrievalService
from projectmind.retrieval.token_utils import count_tokens
from projectmind.retrieval.vector_store.qdrant import (
    QdrantVectorStore,
    VectorDocument,
    VectorSearchHit,
)

__all__ = [
    "RetrievalService",
    "SemanticRetriever",
    "QdrantSemanticRetriever",
    "SentenceTransformerEmbedder",
    "hybrid_search",
    "CandidateReranker",
    "CrossEncoderReranker",
    "QdrantVectorStore",
    "VectorDocument",
    "VectorSearchHit",
    "BM25Retriever",
    "score_candidates",
    "select_within_budget",
    "assemble_context_package",
    "count_tokens",
    "BudgetedItem",
    "CodeEntity",
    "ContextPackage",
    "MemoryRecord",
    "RetrievalResult",
]
