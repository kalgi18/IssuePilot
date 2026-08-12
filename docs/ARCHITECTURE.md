"""Architecture decision record — Phase 0 design summary."""

# IssuePilot Architecture

See the root [README.md](../README.md) for the product overview.

## Principles

1. **Zero cost by default** — Ollama + Sentence Transformers + FAISS + SQLite + BM25.
2. **Evidence over eloquence** — every file/symbol/line claim must validate against the index.
3. **Planning, not autonomous editing** — help humans contribute; do not silently push code.
4. **Hybrid retrieval** — dense + BM25 + symbols + graph, fused with RRF.
5. **Incremental indexing** — content hashes; reuse unchanged files.

## Package map

| Package | Responsibility |
|---------|----------------|
| `issuepilot.api` | FastAPI routes, SSE |
| `issuepilot.config` | Env-based settings |
| `issuepilot.db` | SQLAlchemy models |
| `issuepilot.github` | GitHub client + URL parsing |
| `issuepilot.indexing` | Clone, walk, AST chunk, incremental index |
| `issuepilot.retrieval` | Embeddings, FAISS, BM25, RRF, context packing |
| `issuepilot.graph` | NetworkX dependency graph |
| `issuepilot.llm` | Provider protocols (Ollama default) |
| `issuepilot.planning` | Structured plan schemas + citation validation |
| `issuepilot.workflow` | LangGraph orchestration |
| `issuepilot.mcp` | Optional MCP tool surface |
| `issuepilot.evaluation` | Retrieval / plan benchmarks |
| `issuepilot.security` | Path sandbox, untrusted content rules |
| `issuepilot.observability` | Local node timings |

## Free vs optional

| Feature | Cost |
|---------|------|
| Full analysis workflow | Free (local) |
| GitHub public API | Free (optional PAT for higher limits) |
| OpenAI / Anthropic / Gemini | Not required (not wired as default) |
| Pinecone / hosted vectors | Not used |
| LangSmith | Not used |
