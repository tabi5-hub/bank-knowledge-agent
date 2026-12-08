# Northwind Bank Knowledge Agent

Portfolio project: access-aware knowledge agent for a fictional bank.

## Stack
Python 3.12 with uv, LangChain, Qdrant (local mode), fastembed (dense + BM25), cross-encoder
reranker (fastembed `TextCrossEncoder`), Streamlit, Langfuse, Ragas (later).
LLM: any OpenAI-compatible endpoint, set in `.env`.

## Run
```bash
uv sync                  # install
cp .env.example .env     # first time only, then fill in
uv run pytest            # tests
uv run ruff check .      # lint
uv run ruff format .     # format
```
No ingestion or UI command exists yet. Add each here when it is built.

## Layout
- `data/docs/` documents; front matter is `title`, `department`, `access_level`
- `src/northwind_agent/` code; settings in `config.py`
- `app/` Streamlit; `evals/` seed questions and Ragas; `tests/` pytest

## Rules
- Never commit `.env`, keys, `data/qdrant/` or model caches.
- Model, endpoint and keys come only from `Settings`. Do not hardcode them.
- Access levels are hierarchical: `public` < `staff` < `compliance`.
- Apply the access filter inside the Qdrant query, in every search branch. Never rely on the
  prompt to hide documents, and never send disallowed text to the LLM, the reranker or traces.
- Unknown or missing access level means `public` for the asker; a document without a valid level
  is rejected at ingestion.
- Answers cite their source documents. Without evidence, the agent says it does not know.
- Only fictional data goes to the LLM endpoint.
- Never index `evals/`.
- Add dependencies with `uv add`. Add a test with each behaviour change.
- Record tool and design choices in `DECISIONS.md`; update `CHECKLIST.md` when a check passes.
