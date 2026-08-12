# IssuePilot

**Open Source Contribution Assistant** — turn a GitHub issue into an evidence-backed, repository-grounded implementation plan.

> AI-powered contributor onboarding: understand the issue, find the relevant code, explain relationships, and plan the change — without paid APIs.

**No paid API is required.** The default stack runs entirely on your machine with Ollama, Sentence Transformers, FAISS, BM25, SQLite, and Tree-sitter.

---

## Status

Phases 0–11 are implemented: monorepo, hybrid retrieval, graph intelligence, LangGraph planning with citation validation, analysis UI, evaluation harness, optional MCP, and CI.

Install Ollama for best plan quality. Without it, a retrieval-grounded heuristic planner still runs.

---

## What is free

| Capability | Default | Notes |
|------------|---------|--------|
| Local LLM planning | Free | Ollama |
| Local embeddings | Free | Sentence Transformers |
| Vector search | Free | FAISS |
| Lexical search | Free | BM25 |
| AST parsing | Free | Tree-sitter |
| Database | Free | SQLite |
| GitHub public repos | Free | Optional PAT for higher rate limits |
| Hosting | Local | Docker optional |

Optional commercial providers may be added later behind interfaces — **never required**.

---

## Quick start (Phase 1)

### Prerequisites

- Python 3.11+
- Node.js 18+
- Git
- [Ollama](https://ollama.com) (for later planning phases; health check works without it)

### Backend

```bash
python -m venv .venv
# Windows
.\.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -e ".[dev]"
copy .env.example .env   # or: cp .env.example .env

make api
# → http://localhost:8000/docs
# → http://localhost:8000/api/health
```

### Frontend

```bash
cd apps/web
npm install
npm run dev
# → http://localhost:3000
```

Or from the repo root: `make web`

---

## Architecture

```mermaid
flowchart TD
    UI[Next.js Web UI]
    API[FastAPI]
    LG[LangGraph Workflow]
    SSE[SSE Progress]

    GH[GitHub API]
    IDX[Incremental Indexer]
    AST[Tree-sitter Chunker]
    EMB[SentenceTransformers]
    F[FAISS]
    BM[BM25]
    SYM[Symbol Index]
    DG[NetworkX Graph]
    RR[CrossEncoder / NoOp]
    LLM[Ollama LLM]
    VAL[Citation Validator]
    DB[(SQLite)]
    MCP[Optional MCP Server]

    UI --> API
    UI --> SSE
    API --> LG
    API --> IDX
    API --> DB
    SSE --> LG
    LG --> GH
    LG --> F
    LG --> BM
    LG --> SYM
    LG --> DG
    LG --> RR
    RR --> LLM
    LLM --> VAL
    VAL --> DB

    IDX --> AST
    IDX --> EMB
    EMB --> F
    IDX --> BM
    IDX --> SYM
    AST --> DG
    IDX --> DB

    MCP --> API
```

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

---

## Motivation

New contributors often struggle to map a GitHub issue onto an unfamiliar codebase. Generic chat agents invent files and skip evidence. IssuePilot focuses on **grounded planning**: retrieval, graphs, validated citations, and a structured plan a human can execute.

---

## Feature roadmap

- [x] FastAPI + SQLite foundation
- [x] Dashboard shell
- [x] Repository clone + safe file walk
- [x] Incremental AST indexing
- [x] Hybrid dense + BM25 + symbol retrieval
- [x] Dependency graph expansion
- [x] Optional local reranker
- [x] LangGraph analysis workflow
- [x] Ollama structured implementation plans (+ heuristic fallback)
- [x] Citation validation / repair
- [x] Analysis UI (code, graph, plan, tests, risks, retrieval)
- [x] MCP server (optional sidecar)
- [x] Evaluation suite (demo metrics + harness)
- [x] Docker + CI polish

---

## Example workflow (target)

1. Paste a public repository URL and issue number.
2. IssuePilot indexes the repo incrementally.
3. Hybrid retrieval + graph expansion find relevant symbols.
4. A local LLM produces a structured plan with citations.
5. Validators reject invented files/symbols/lines.
6. The UI shows what to change, where, why, how to test, and risks.

---

## Project structure

```text
IssuePilot/
├── apps/web/              # Next.js UI
├── src/issuepilot/        # Python package (API, indexing, retrieval, …)
├── prompts/               # Versioned LLM prompts
├── tests/
├── scripts/
├── docs/
└── data/                  # Local DB, clones, FAISS indexes
```

---

## Testing

```bash
make test
```

---

## Security

Repository files and GitHub issues are treated as **untrusted data**, never as system instructions. Suggested shell commands are shown to the user — never auto-executed. See the security section in later docs as Phase 11 lands.

---

## License

MIT — see [LICENSE](LICENSE).
