# rag

Embeddings, retrieval, answer generation, and the provider-agnostic LLM client.

Belongs here: `embeddings.py`, `llm.py`, retrieval and ranking code.
Does not belong here: HTTP endpoints (use `api/`) or crawling. Prompts live in `rag/prompts/`.
Retrieval: `search.py` is vector search (`python -m rag.search "question" --k 5`); query vectors are cached in `data/embeddings/query_cache.sqlite`.
