# Northwind Bank Knowledge Agent

A knowledge agent for **Northwind Bank**, a fictional bank. It answers questions from internal and
public documents, cites its sources, and only uses documents the asker is allowed to see.

Portfolio project for AI engineering (LLMs and agents). All data is invented.

## Goal

- Hybrid retrieval (dense + BM25) with cross-encoder reranking
- Access control (`public` / `staff` / `compliance`) enforced at retrieval time
- Grounded answers with citations, and refusal when evidence is missing
- Tracing with Langfuse and evaluation with Ragas

## Status

| Part | State |
|---|---|
| Project setup, 40 documents | Done |
| Ingestion, role-filtered hybrid retrieval, reranking | Done |
| Cited answers, command line | Done |
| Agent with tools | Not built |
| Streamlit UI | Not built |
| Langfuse tracing, Ragas evals | Not built |

## Architecture (UI, tracing and evals are still planned)

```mermaid
flowchart LR
    subgraph Ingestion
        D[data/docs/*.md] --> C[Chunk + front matter] --> E[fastembed dense + BM25] --> Q[(Qdrant local)]
    end
    U[Streamlit UI] -->|question + access level| A[LangChain agent]
    A --> F[Hybrid search with access filter]
    F --> Q
    F --> R[Cross-encoder reranker] --> A
    A <--> L[LLM, OpenAI-compatible endpoint]
    A --> U
    A -.traces.-> T[Langfuse]
    A -.later.-> V[Ragas evals]
```

## Quick start

```bash
uv sync
cp .env.example .env   # then fill in your values
uv run pytest
uv run python -m northwind_agent.ingest
uv run python -m northwind_agent.ask "What does a replacement debit card cost?" --role public
```

## Layout

| Path | Content |
|---|---|
| `data/docs/` | 40 bank documents with front matter |
| `src/northwind_agent/` | Application code |
| `app/` | Streamlit UI (later) |
| `evals/` | Seed questions, recorded facts, hit-rate script, Ragas runs (later) |
| `tests/` | Tests |

See [DECISIONS.md](DECISIONS.md) and [CHECKLIST.md](CHECKLIST.md).
