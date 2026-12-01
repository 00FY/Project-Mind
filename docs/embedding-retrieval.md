# Embedding benchmark and semantic retrieval

ProjectMind's existing BM25 path remains the default. Semantic retrieval is an
optional local capability backed by Sentence Transformers; model files are
downloaded by Hugging Face the first time a selected model is loaded and then
cached locally. Qdrant local mode persists vectors on disk without a separate
server for development.

## Install and benchmark

From the repository root, install the project and optional embedding package:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
python -m pip install -e ".[embeddings]"
```

Create a labeled dataset using project-specific code and memory examples. Each
query should list every document ID considered relevant:

```json
{
  "documents": [
    {"id": "auth-validator", "text": "JWTManager validates access tokens."},
    {"id": "db-connect", "text": "Database connection setup and pooling."}
  ],
  "queries": [
    {"query": "Where are login credentials checked?", "relevant_ids": ["auth-validator"]}
  ]
}
```

Save it as `benchmark-data.json` and run:

```bash
python -m projectmind.retrieval.embedding_benchmark benchmark-data.json --k 5 --output benchmark-results.json
```

The defaults compare `all-MiniLM-L6-v2`, `bge-small-en-v1.5`, and `e5-small-v2`.
The report includes Recall@K, MRR, vector dimensions, total embedding time, and
mean in-memory search time. Results sort by MRR and then Recall@K. Run on the
same labeled data and hardware before selecting a model. The included models
are English focused; multilingual projects should benchmark multilingual
candidates too. Initial model download time is excluded from embedding time,
so benchmark each model again after it has been cached.

## Use semantic or hybrid search

```python
from projectmind.retrieval import (
    MemoryRecord, MemoryType, CodeEntity, SemanticRetriever, SentenceTransformerEmbedder,
    hybrid_search,
)

memories = [MemoryRecord(id="m1", type=MemoryType.FACT, content="JWTManager validates access tokens")]
code = [CodeEntity(id="auth.py:8", name="validate_token", file="auth.py", snippet="...")]
embedder = SentenceTransformerEmbedder("BAAI/bge-small-en-v1.5")
semantic_results = SemanticRetriever(memories, code, embedder=embedder).search(
    "Where are login credentials checked?", top_k=5
)
hybrid_results = hybrid_search(
    "Where are login credentials checked?", memories, code, embedder, top_k=5
)
```

The hybrid helper fuses independent BM25 and semantic rankings with RRF. Both
retrievers return the existing `RetrievalResult` contract; `score` is cosine
similarity for semantic-only results and the RRF score for hybrid results,
while `bm25_score` and `semantic_score` retain component scores in hybrid
results. This module embeds the in-memory candidate set on construction; a
persistent vector index and source synchronization are later Qdrant work.

## Use the retrieval service

The service remains BM25-only by default, so existing integrations do not load
an embedding model. To opt into semantic or hybrid retrieval, install the
`embeddings` extra and choose the mode when constructing the service:

```python
from projectmind.retrieval import RetrievalService, SentenceTransformerEmbedder

embedder = SentenceTransformerEmbedder("BAAI/bge-small-en-v1.5")
retriever = RetrievalService(
    code_intelligence=code_service,
    project_memory=memory_service,
    retrieval_mode="hybrid",  # "semantic" is also supported
    embedder=embedder,
)
context = retriever.get_context("Where are login credentials checked?")
```

Passing an embedder lets an application control model loading and reuse one
loaded model across services. If omitted in semantic or hybrid mode, the
service loads `BAAI/bge-small-en-v1.5` when it is constructed. The chosen mode
is recorded in `ProjectContext.retrieval_notes`.

## Persist and synchronize vectors with Qdrant

Install both optional components:

```bash
python -m pip install -e ".[retrieval]"
```

`QdrantVectorStore` uses an embedded local database at
`.projectmind/qdrant` by default. It creates stable point UUIDs from the
namespace, item type, and source record ID; repeated upserts update the same
point. Payloads retain the source ID, type, text, and caller-supplied metadata.
`sync()` upserts current vectors and removes records that disappeared from
that namespace. `rebuild()` replaces the namespace's indexed records. Keep
the same collection and vector dimension for a given model; create a new
collection when switching to a model with a different vector dimension. The
`.projectmind/` folder is ignored by Git.

```python
from projectmind.retrieval import (
    CodeEntity,
    MemoryRecord,
    MemoryType,
    QdrantSemanticRetriever,
    QdrantVectorStore,
    SentenceTransformerEmbedder,
)

memories = [
    MemoryRecord(id="m1", type=MemoryType.FACT, content="JWTManager validates access tokens")
]
code = [CodeEntity(id="auth.py:8", name="validate_token", file="auth.py", snippet="...")]
embedder = SentenceTransformerEmbedder("BAAI/bge-small-en-v1.5")

with QdrantVectorStore(path=".projectmind/qdrant", namespace="my-project") as store:
    retriever = QdrantSemanticRetriever(memories, code, store, embedder)
    results = retriever.search("Where are login credentials checked?", top_k=5)
```

Constructing `QdrantSemanticRetriever` embeds and synchronizes the supplied
corpus. Pass the complete corpus to keep stale-record cleanup accurate. The
current `RetrievalService` inputs are query-limited by the Member 1 and Member
2 interfaces, so use this adapter with a complete corpus provider before
making Qdrant the service's default index. Existing BM25 and in-memory hybrid
modes continue to work without Qdrant.

Qdrant's persistent local mode is documented in the
[Python client README](https://github.com/qdrant/qdrant-client#local-mode); its
point API documents idempotent upserts and deletion
[here](https://qdrant.tech/documentation/manage-data/points/).

## Rerank retrieved candidates

Cross-encoder reranking is opt-in. It scores each query/candidate pair, so
apply it to a limited candidate set rather than the whole project. Sentence
Transformers documents this retrieve-then-rerank pattern and notes that MS
MARCO models return logits; ProjectMind keeps the raw score in `rerank_score`
and uses a sigmoid-normalized value as the budget relevance score.

```python
from projectmind.retrieval import (
    CrossEncoderReranker,
    RetrievalService,
    SentenceTransformerEmbedder,
)

retriever = RetrievalService(
    code_intelligence=code_service,
    project_memory=memory_service,
    retrieval_mode="hybrid",
    embedder=SentenceTransformerEmbedder("BAAI/bge-small-en-v1.5"),
    reranker=CrossEncoderReranker("cross-encoder/ms-marco-MiniLM-L6-v2"),
    rerank_candidate_limit=50,
)
context = retriever.get_context("Where are login credentials checked?")
```

Creating `CrossEncoderReranker` loads the model, which downloads on first use if
it is not cached. Omitting `reranker` preserves the existing fast retrieval
path. See [Sentence Transformers cross-encoder usage](https://www.sbert.net/docs/cross_encoder/usage/usage.html)
for model behavior and the tradeoff between pairwise scoring accuracy and
latency.

## Context deduplication and budget accounting

Before budget selection, exact duplicate memory facts and duplicate snippets
from the same file are collapsed. The package keeps all contributing source
IDs and retrieval component scores for traceability. Code from different
files is kept separate. The budget reserves space for the project summary,
warnings, IDs, score metadata, and source references; the old fallback that
could append unbudgeted items has been removed. Compression is deterministic
and does not paraphrase or truncate source code.

## Evaluate against the BM25 baseline

Use the labeled dataset described earlier; a larger project-specific set is
more useful than the included small smoke sample. Run:

```bash
python -m projectmind.retrieval.evaluation docs/embedding-benchmark-sample.json \
  --model BAAI/bge-small-en-v1.5 \
  --reranker cross-encoder/ms-marco-MiniLM-L6-v2 \
  --k 5 --token-budget 1000 --output evaluation-results.json
```

The report compares BM25, semantic, hybrid RRF, and optionally reranked hybrid
results using Precision@K, Recall@K, MRR, and NDCG@K. It also reports mean
latency, budget-selected context tokens, token reduction versus including the
whole corpus, and ranking deltas versus BM25. Model loading and a warm-up query
are excluded from latency. Answer quality is not inferred from retrieval
metrics; evaluate generated answers separately with the same questions and
model settings.
