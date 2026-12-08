# Checklist: how we prove it works

Tick a box only after running the check. Targets are initial and may change after a baseline.

## Setup
- [x] `uv sync` succeeds on Python 3.12
- [x] `uv run pytest` passes (30 documents, valid front matter, 15 / 9 / 6 by access level)
- [x] `uv run ruff check .` passes
- [x] `git check-ignore .env` prints `.env`

## Ingestion
- [ ] Every document is indexed; every chunk has title, department, access level and source file
- [ ] Re-running ingestion creates no duplicates

## Retrieval (on `evals/seed_questions.md`)
- [ ] Hit rate@5 of at least 90% for answerable questions
- [ ] Hybrid beats dense-only and BM25-only, or the result is explained
- [ ] Reranker improves MRR over hybrid alone; latency recorded
- [ ] Two-document questions retrieve both documents

## Access control
- [ ] Zero disallowed chunks for every question at every level (automated test)
- [ ] Disallowed text never reaches reranker, LLM or traces
- [ ] Prompt injection asking for restricted content leaks nothing

## Answers
- [ ] Every answer cites sources that contain the claim
- [ ] Unanswerable and not-permitted questions get a refusal, without hinting at hidden content
- [ ] Similar figures are not mixed up (for example debit vs credit card replacement fee)

## Evals (Ragas)
- [ ] Faithfulness at least 0.9
- [ ] Context precision and recall recorded, with model and date

## Operations
- [ ] A Langfuse trace shows retrieval, rerank and LLM spans with latency and tokens
- [ ] Switching the LLM endpoint needs only `.env` changes
- [ ] Streamlit app answers a question at each access level
