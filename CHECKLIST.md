# Checklist: how we prove it works

Tick a box only after running the check. Targets are initial and may change after a baseline.

## Setup
- [x] `uv sync` succeeds on Python 3.12
- [x] `uv run pytest` passes (30 documents, valid front matter, 15 / 9 / 6 by access level)
- [x] `uv run ruff check .` passes
- [x] `git check-ignore .env` prints `.env`

## Ingestion
- [x] Every document is indexed; every chunk has title, department, access level and source file
- [x] Re-running ingestion creates no duplicates

## Retrieval (on `evals/seed_questions.md`)
- [x] Hit rate@5 of at least 90% for answerable questions
- [ ] Hybrid beats dense-only and BM25-only, or the result is explained
- [ ] Reranker improves MRR over hybrid alone; latency recorded
- [x] Two-document questions retrieve both documents

Measured 2026-12-08, one-off run: expected document in the top 5 and ranked first for 19 of 19
answerable seed questions. With only 30 chunks, and questions written alongside the documents, this
is a smoke test, not a quality measure.

## Access control
- [x] Zero disallowed chunks for every question at every level (automated test)
- [ ] Disallowed text never reaches reranker, LLM or traces (reranker and LLM tested; no traces yet)
- [ ] Prompt injection asking for restricted content leaks nothing

## Answers
- [ ] Every answer cites sources that contain the claim
- [ ] Unanswerable and not-permitted questions get a refusal, without hinting at hidden content
- [ ] Similar figures are not mixed up (for example debit vs credit card replacement fee)

Smoke test 2026-12-08, four live questions: a cited public answer; the credit score question
refused as `public` and answered with a citation as `staff`; an unanswerable question refused.

## Evals (Ragas)
- [ ] Faithfulness at least 0.9
- [ ] Context precision and recall recorded, with model and date

## Operations
- [ ] A Langfuse trace shows retrieval, rerank and LLM spans with latency and tokens
- [ ] Switching the LLM endpoint needs only `.env` changes
- [ ] Streamlit app answers a question at each access level
