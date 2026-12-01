# Embedding benchmark and semantic retrieval

ProjectMind's existing BM25 path remains the default. Semantic retrieval is an
optional local capability backed by Sentence Transformers; model files are
downloaded by Hugging Face the first time a selected model is loaded and then
cached locally. No Qdrant service is needed for this in-memory first milestone.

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
