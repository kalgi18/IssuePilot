# IssuePilot

**Open Source Contribution Assistant** - turn a GitHub issue into an evidence-backed, repository-grounded implementation plan.

> AI-powered contributor onboarding: understand the issue, find the relevant code, explain relationships, and plan the change - without paid APIs.

**No paid API is required.** The default stack runs entirely on your machine with Ollama, Sentence Transformers, FAISS, BM25, SQLite, and Tree-sitter.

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

Optional commercial providers may be added later behind interfaces, but they are **never required**.

## Features

- Hybrid code retrieval (dense + BM25 + symbols)
- Incremental AST-aware repository indexing
- Dependency graph expansion
- Optional local reranking
- LangGraph analysis workflow
- Structured implementation plans via Ollama (heuristic fallback if Ollama is offline)
- Citation validation so invented files/symbols/lines are rejected
- Analysis UI for overview, code, plan, tests, risks, graph, and retrieval explainability
- Optional MCP sidecar
- Evaluation harness and Docker support

## Prerequisites

- Python 3.11+
- Node.js 18+
- Git
- [Ollama](https://ollama.com) (recommended for higher-quality plans; the app still runs without it)

## Quick start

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
# -> http://localhost:8000/docs
# -> http://localhost:8000/api/health
```

### Frontend

```bash
cd apps/web
npm install
npm run dev
# -> http://localhost:3000
```

Or from the repo root: `make web`

### Configuration

Copy `.env.example` to `.env`. Defaults work for local use. Common optional fields:

- `GITHUB_TOKEN` - higher GitHub API rate limits
- `LLM_MODEL` - leave `auto`, or set a local Ollama model such as `qwen2.5-coder:3b`
- `HARDWARE_PROFILE` - `low`, `balanced`, or `high`

Frontend API URL (optional): copy `apps/web/.env.local.example` to `apps/web/.env.local`.

## Example workflow

1. Paste a public repository URL and issue number.
2. IssuePilot indexes the repo incrementally.
3. Hybrid retrieval and graph expansion find relevant symbols.
4. A local LLM produces a structured plan with citations.
5. Validators reject invented files, symbols, and lines.
6. The UI shows what to change, where, why, how to test, and risks.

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

## Motivation

New contributors often struggle to map a GitHub issue onto an unfamiliar codebase. Generic chat agents invent files and skip evidence. IssuePilot focuses on grounded planning: retrieval, graphs, validated citations, and a structured plan a human can execute.

## Project structure

```text
IssuePilot/
├── apps/web/              # Next.js UI
├── src/issuepilot/        # Python package (API, indexing, retrieval, ...)
├── prompts/               # Versioned LLM prompts
├── tests/
├── scripts/
├── docs/
└── data/                  # Local DB, clones, FAISS indexes
```

## Testing

```bash
make test
```

## Evaluation

```bash
make evaluate
# or: python -m issuepilot.evaluation.run_benchmark
```

## Security

Repository files and GitHub issues are treated as untrusted data, never as system instructions. Suggested shell commands are shown to the user and never auto-executed.

## License

MIT - see [LICENSE](LICENSE).
