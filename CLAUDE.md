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

uv run python -m northwind_agent.ingest                          # rebuild the index
uv run python evals/hit_rate.py                                  # retrieval hit rates
uv run --group evals python evals/run_ragas.py                   # judged scores; resumes
uv run python evals/run_refusals.py                              # "I don't know" rate
                                                                 # --run <date> continues a run
                                                                 # --answer-env .env.space: answers from another endpoint
uv run streamlit run app/streamlit_app.py                        # chat app
uv run python -m northwind_agent.ask "question" --role staff     # public | staff | compliance
                                                                 # add --include-superseded for audits
```
Re-run ingest after changing documents, chunk settings or embedding models. The first run downloads
the models.

## Layout
- `data/docs/` documents; front matter is `title`, `department`, `access_level`, plus
  `superseded_by` on replaced documents
- `src/northwind_agent/` code; settings in `config.py`
- `app/` Streamlit; `evals/` seed questions and Ragas; `tests/` pytest
- `src/northwind_agent/demo.py` and `bootstrap.py` are for the public demo (limits, friendly errors, index at startup); it runs on Streamlit Community Cloud

## Rules
- Never commit `.env`, keys, `data/qdrant/` or model caches.
- Model, endpoint and keys come only from `Settings`. Do not hardcode them.
- Access levels are hierarchical: `public` < `staff` < `compliance`.
- Apply the access filter inside the Qdrant query, in every search branch. Never rely on the
  prompt to hide documents, and never send disallowed text to the LLM, the reranker or traces.
- A missing role means `public`; an unknown role is an error. A document without a valid level
  is rejected at ingestion.
- Superseded documents are excluded from search by default. `include_superseded` never widens
  what a role may read.
- Answers cite their source documents. Without evidence, the agent says it does not know.
- Only fictional data goes to the LLM endpoint.
- The CLI and the app both call `pipeline.ask_question`. Do not add retrieval or answer logic
  to either.
- Never show one role's history or sources to another role.
- The app never shows exception text to visitors; details go to the log and to traces, with a reference.
- Never index `evals/`.
- When a document changes, keep `evals/facts.yaml` true. Do not edit documents or questions only
  to raise a hit rate.
- Add dependencies with `uv add`. Add a test with each behaviour change.
- Record tool and design choices in `DECISIONS.md`; update `CHECKLIST.md` when a check passes.
