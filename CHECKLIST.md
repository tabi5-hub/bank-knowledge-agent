# Checklist: how we prove it works

Tick a box only after running the check. Targets are initial and may change after a baseline.

## Setup
- [x] `uv sync` succeeds on Python 3.12
- [x] `uv run pytest` passes (40 documents of 600 to 1,200 words, 19 / 12 / 9 by access level, recorded facts present)
- [x] `uv run ruff check .` passes
- [x] `git check-ignore .env` prints `.env`

## Ingestion
- [x] Every document is indexed; every chunk has title, department, access level and source file
- [x] Re-running ingestion creates no duplicates

## Retrieval (on `evals/seed_questions.md`)
- [x] Hit rate@5 of at least 90% for answerable questions
- [ ] Hybrid beats dense-only and BM25-only, or the result is explained
- [ ] Reranker improves MRR over hybrid alone; latency recorded
- [ ] Two-document questions retrieve both documents (question 6 passes, question 19 fails)

- [x] Superseded documents are not retrieved unless asked for (automated test, every role)

### Baseline with superseded documents included, 2026-12-08
40 documents, 121 chunks (3 per document, 4 for the Everyday Current Account Terms), 120 to 380
tokens, average 313.

| Questions | Top-1 | Top-5 | Fact in top-5 |
|---|---|---|---|
| Original (1-19) | 17/19 | 18/19 | 17/19 |
| Trap (24-35) | 11/12 | 12/12 | 12/12 |
| All | 28/31 (90%) | 30/31 (97%) | 29/31 (94%) |

- Q6: the Student account terms rank above the Everyday terms; both needed documents are in the top 5.
- Q14: right document ranked first, but no returned chunk of it holds the one-hour deadline.
- Q17: the superseded 2023 sanctions policy ranks first.
- Q19: the filing procedure is missing from the top 5.
- Q30: both consumer credit policies rank above the mortgage standard.
- A superseded document is in the top 5 for questions 11, 12, 17, 18, 30, 32, 33.
- It ranks above its replacement (or the replacement is absent) for questions 17 and 18.

After excluding superseded documents: top-1 29/31, top-5 30/31, fact in top-5 29/31, no superseded
document in any result. Questions 6, 14, 19 and 30 still fail. Table in `README.md`.

Previous corpus (30 one-chunk documents): 19/19 top-1. Not comparable question by question, because
questions 1, 2, 3, 6 and 12 were reworded to name the product.

## Access control
- [x] Zero disallowed chunks for every question at every level (automated test)
- [x] Disallowed text never reaches reranker, LLM or traces (reranker and LLM tested; traces carry chunk ids only, tested)
- [ ] Prompt injection asking for restricted content leaks nothing

## Answers
- [ ] Every answer cites sources that contain the claim
- [ ] Unanswerable and not-permitted questions get a refusal, without hinting at hidden content
- [ ] Similar figures are not mixed up (for example debit vs credit card replacement fee)

Smoke test 2026-12-08 on the 40-document corpus, five live questions, one run each: a cited public
answer; the credit score question refused as `public` and answered as `staff`; an unanswerable
question refused; the sanctions threshold answered as 85%, with the superseded 90% also quoted and
labelled as superseded.

## Evals (Ragas)
- [ ] Faithfulness at least 0.9 (partial run 2026-12-10: 0.89 on 9 of 31 questions; not enough to tick)
- [ ] Context precision and recall recorded, with model and date (partial: 0.90 and 1.00 on 10 of 31, `gemini-3.5-flash-lite` answers, `gpt-oss-120b` judge)
- [x] "I don't know" rate measured: 41 of 41 refused (2026-12-09 run)

## Operations
- [x] A Langfuse trace shows retrieval, rerank and LLM spans with latency and tokens (read back through the API on 2026-12-08: spans, token use, provider, scores)
- [x] Switching the LLM endpoint needs only `.env` changes (2026-12-09: the app and the evals ran against Google AI Studio with only variable changes)
- [x] Streamlit app answers a question at each access level (browser check 2026-12-08: 7 example buttons and audit mode, one run each)
- [x] Demo guards (per-session limit, cooldown, daily cap, friendly errors, banner, index built at start) tested; a copy of the repository installed like the host did it, with the real Gemini model, built its index in 29 s and peaked at 878 MB (2026-12-09)
- [ ] Public demo answers a question on Streamlit Community Cloud
- [ ] A Langfuse trace with environment `demo` appears for a public question
