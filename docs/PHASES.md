# Implementation phases

| Phase | Focus | Status |
|-------|--------|--------|
| 0 | Architecture & design | Done |
| 1 | Foundation | Done |
| 2 | GitHub ingestion | Done |
| 3 | Incremental AST indexing | Done |
| 4 | Hybrid retrieval | Done |
| 5 | Dependency graph | Done |
| 6 | Local reranker | Done |
| 7 | LangGraph workflow | Done |
| 8 | LLM planning + citation validation | Done |
| 9 | Analysis UI | Done |
| 10 | Evaluation harness | Done |
| 11 | MCP + CI polish | Done |

## Notes

- Default path remains **100% free** (Ollama + Sentence Transformers + FAISS + BM25 + SQLite).
- If Ollama is offline, HeuristicLLMProvider still produces a retrieval-grounded plan.
- Citation validator rejects invented files/symbols/lines before plans are shown as complete.
