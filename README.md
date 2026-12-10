# Northwind Bank Knowledge Agent

## Demo

Live demo: https://northwind-bank-agent.streamlit.app (fictional bank; the role picker is a demo control)

| `public` | `staff` |
|---|---|
| ![Public role: the question "credit score" is answered with I don't know](docs/demo-public.png) | ![Staff role: the same question is answered with the minimum score of 620, with citations](docs/demo-staff.png) |

_Same question, different role: the access filter hides the staff-only policy from public users._

## Overview

A knowledge agent for **Northwind Bank**, a fictional bank. It answers questions from internal and
public documents, cites its sources, and only uses documents the asker is allowed to see.

Portfolio project for AI engineering (LLMs and agents). All data is invented.

**What this shows:** RAG with hybrid search and reranking, access control, grounded answers, measured retrieval quality, and a Claude Code workflow.

## Goal

- Hybrid retrieval (dense + BM25) with cross-encoder reranking
- Access control (`public` / `staff` / `compliance`) enforced at retrieval time
- Grounded answers with citations, and refusal when evidence is missing
- Tracing with Langfuse and evaluation with Ragas (planned)

## Status

| Part | State |
|---|---|
| Project setup, 40 documents | Done |
| Ingestion, role-filtered hybrid retrieval, reranking | Done |
| Cited answers, command line | Done |
| Used as a search tool by the KYC due-diligence agent | Planned (separate repo) |
| Streamlit chat app | Done |
| Langfuse tracing, Ragas evals | Not built |

## Architecture

Solid lines are built. Dashed lines are planned.

```mermaid
flowchart TB
    subgraph ingest["Ingestion"]
        D["data/docs/*.md"] --> C["Chunks + front matter"] --> E["fastembed: dense + BM25"]
    end
    E --> Q[("Qdrant local mode")]

    UI["Streamlit chat app: question + role"] --> S["Hybrid search<br/>filter: role access, no superseded"]
    CLI["Command line: question + role"] --> S["Hybrid search<br/>filter: role access, no superseded"]
    Q --> S
    S --> F["RRF fusion: top 20"]
    F --> R["Cross-encoder rerank: top 5"]
    R --> L["LLM answers from these chunks only<br/>OpenAI-compatible endpoint"]
    L --> V["Citation check"]
    V --> O["Cited answer, or: I don't know<br/>shown in the app or terminal"]

    K["KYC due-diligence agent<br/>(planned, separate repo)"] -. "search tool" .-> S
    style K stroke-dasharray: 5 5
```

## Results

Retrieval on 31 answerable seed questions, before and after excluding superseded documents.
Measured 2026-12-08 on 40 documents (121 chunks) with `uv run python evals/hit_rate.py`.

| Measure | Before | After |
|---|---|---|
| Top-1 document hit rate | 28/31 (90%) | 29/31 (94%) |
| Top-5 document hit rate | 30/31 (97%) | 30/31 (97%) |
| Answer text in the top 5 chunks | 29/31 (94%) | 29/31 (94%) |
| Questions with a superseded document in the top 5 | 7 | 0 |
| Questions with a superseded document above its replacement | 2 | 0 |
| Questions with a superseded document ranked first | 1 | 0 |

The one top-1 gain is question 17, where the 2023 sanctions policy had ranked first.

**Read these with care.** The corpus is small and invented, and one author wrote the documents, the
questions and the expected answers. They measure retrieval only, not the quality of answers.
The reference answers used for the judged scores were reviewed by the author against the documents.

## Known failures

In all four, the chunk holding the answer was among the 20 search candidates. The ideas below are
untested.

| Q | What happens | What I would try next |
|---|---|---|
| 6. Stolen Everyday account card | The Student account terms rank first. The Everyday chunk is second. | Detect the product named in the question and filter or boost on it. |
| 14. Reporting a lost staff laptop | The right document ranks first, but the chunk with the one-hour rule is 2nd in search and 11th after reranking, so it is dropped. | Smaller, section-sized chunks, because that chunk mixes nine sections. Or add the neighbouring chunks of a top hit. |
| 19. Deadlines from alert to filing (two documents) | The filing procedure chunk is 6th in search and 6th after reranking, one place outside the top 5. | Split the question into one search per step. Raising the top 5 to 6 would fit the test rather than fix the cause. |
| 30. Minimum mortgage credit score | The Consumer Credit Policy ranks first, the Mortgage Underwriting Standard second, in search and after reranking. | Compare a stronger reranker (`BAAI/bge-reranker-base`) on all questions, with its latency. |

Questions 6 and 30 fail only on the first position; the right chunk still reaches the LLM.

## Run the chat app

```bash
uv sync
cp .env.example .env   # first time only, then fill in
uv run python -m northwind_agent.ingest
uv run streamlit run app/streamlit_app.py
```

Pick a role in the sidebar and try the example buttons. Ask for the minimum credit score as
`public`, then as `staff`, to see the access filter. The role picker is a demo control, not a login.
Questions and the retrieved chunks are sent to the LLM endpoint in `.env`.

## Quick start

```bash
uv sync
cp .env.example .env   # then fill in your values
uv run pytest
uv run python -m northwind_agent.ingest
uv run python -m northwind_agent.ask "What does a replacement debit card cost?" --role public
# audits: also search replaced documents
uv run python -m northwind_agent.ask "What was the old sanctions threshold?" --role compliance --include-superseded
```

## Layout

| Path | Content |
|---|---|
| `data/docs/` | 40 bank documents with front matter |
| `src/northwind_agent/` | Application code |
| `app/` | Streamlit chat app |
| `evals/` | Seed questions, recorded facts, hit-rate script, Ragas runs (later) |
| `tests/` | Tests |

See [DECISIONS.md](DECISIONS.md) and [CHECKLIST.md](CHECKLIST.md).
