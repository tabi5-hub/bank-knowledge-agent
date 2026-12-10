# Decisions

| Choice | Why | Rejected | Trade-off |
|---|---|---|---|
| Python 3.12 + uv | Wide library support; fast, locked, reproducible installs | pip + venv, Poetry | uv is newer for some teams |
| LangChain | Common in AI engineering roles; model and tool abstractions, Langfuse callback | Plain SDK, LlamaIndex | Extra abstraction; keep core retrieval readable |
| Qdrant local mode | Native dense + sparse vectors, payload filtering, no server to run | Chroma, FAISS, pgvector | One process can open the storage at a time; not for production scale |
| fastembed | ONNX on CPU, no `torch`, one library for dense, BM25 and reranking | sentence-transformers | Smaller model catalogue |
| Hybrid search (dense + BM25) | Dense finds paraphrases; BM25 finds exact terms, product names and numbers | Dense only | Two vectors per chunk and a fusion step |
| Cross-encoder reranker | Reads query and passage together, better ordering of top results | LLM reranking | Added latency per query |
| Streamlit | Fast demo UI in Python | React, Gradio | Limited layout control, no real authentication |
| Langfuse | Traces of retrieval and LLM calls, open source, self-hostable | LangSmith | Separate service and keys |
| Ragas (later) | Standard RAG metrics: faithfulness, context precision and recall | Hand-rolled judging only | Needs an LLM judge; scores vary with the model |
| OpenAI-compatible endpoint | Swap FreeLLMAPI for Claude by editing `.env` | Provider SDK in code | Provider-specific features unavailable |
| pydantic-settings | Typed config, secrets masked in output | `os.getenv` | One more dependency |
| Markdown + front matter | Readable, diffable, metadata travels with the text | PDF, database | Skips real-world document parsing |
| Access filter at retrieval | The LLM cannot leak what it never receives | Prompt instructions | Access level must be on every chunk |

## Ingestion, retrieval and answers

| Choice | Why | Rejected | Trade-off |
|---|---|---|---|
| `BAAI/bge-small-en-v1.5` (dense, 384 dim) | Small, fast on CPU, good English retrieval | `all-MiniLM-L6-v2` (reads only 256 tokens), larger BGE | English only |
| `Qdrant/bm25` with IDF, measured `avg_len` | Exact terms and numbers; IDF favours rare words | Default `avg_len` of 256, longer than these documents | Re-measured on each ingest, using a private fastembed method |
| `Xenova/ms-marco-MiniLM-L-6-v2` reranker | 80 MB, fast on CPU | `bge-reranker-base` (about 1 GB) | Trained on web search, not banking |
| Chunks up to 400 tokens, 50 overlap | Embedder and reranker stop at 512, and the reranker also reads the question | 500 tokens | More chunks for long documents |
| Split at markdown headings; title and section on each chunk | Keeps sections whole and each chunk understandable alone | Fixed-size splitting | Relies on well-formed markdown |
| `qdrant-client` directly | Filter placement is visible and testable | `langchain-qdrant` | More code |
| Filter inside both search branches, plus a post-check | Disallowed chunks are never candidates | Filtering results afterwards; prompt rules | Filter must be repeated per branch |
| RRF fusion | Merges by rank; dense and BM25 scores are not comparable | Weighted score sum | Ignores how large score gaps are |
| Rerank 20, keep 5 | Wide recall, small prompt | Reranking everything | Latency grows with candidates |
| Citation check in code | Rejects replies with no citation or an unsupplied title | Trusting the prompt | Does not prove the source supports the claim; can reject a correct reply with a malformed citation |
| Rebuild the index on every ingest | Simple, no stale or duplicate chunks | Incremental updates | Re-embeds everything |

## Realistic corpus

| Choice | Why | Rejected | Trade-off |
|---|---|---|---|
| 40 documents of 600 to 1,200 words | Several chunks per document, so ranking and chunking matter | The original one-chunk documents | More text to keep consistent |
| Near-duplicate products and overlapping procedures | Realistic confusion between similar figures | Distinct topics only | Questions must name the product |
| `evals/facts.yaml` frozen before rewriting | A rewrite cannot silently drop or change a fact | Manual review | Matches exact wording, not meaning |
| Superseded documents excluded by default, inside the search filter | Old figures never reach the LLM or take candidate slots | Down-ranking; prompt rules alone | Questions about old rules need `--include-superseded` |
| `--include-superseded` for audits, open to every role | Role access still applies | A separate auditor role | No record of who used it |
| Old chunks marked in the prompt | Only the first chunk of an old document says it is superseded | Relying on the text | The model can still ignore the mark |
| Evidence text per seed question | The right document is not enough if the chunk lacks the answer | Document hit rate only | Exact text match |

## Chat app

| Choice | Why | Rejected | Trade-off |
|---|---|---|---|
| `pipeline.ask_question` shared by CLI and app | One path to test and secure | Logic in each front end | One more module |
| Open Qdrant per question, behind a lock | Local mode allows one client; the CLI stays usable while the app runs | One cached client | Reopening cost per question; questions are searched one at a time; a CLI search at the same instant fails |
| History kept per role | Restricted text never carries over to a lower role | One shared history | Switching role shows a different conversation |
| History not sent to the LLM | Same behaviour as the CLI; nothing to leak between turns | Follow-up rewriting | Follow-up questions do not work |
| Same `I don't know` for blocked and unanswerable | Does not reveal that restricted documents exist | "You lack access" | A user cannot tell why |

## Tracing and evals

| Choice | Why | Rejected | Trade-off |
|---|---|---|---|
| Tracing wired in `pipeline.ask_question`, off without working keys | Covers CLI and app; the app never depends on Langfuse | Tracing in each front end | A bad key only shows as a log warning |
| Chunk ids in traces, no chunk text | Restricted text stays out of traces | Full prompts in traces | Look up a chunk by id to read it |
| Answers by `gemini-3.6-flash` through FreeLLMAPI (2026-12-08 run) | `gemini-3.7-flash`, the first choice, kept failing on the free gateway | Waiting for 3.7 | Superseded the next day; its 12 answers and 3 partial scores stay in `evals/results/2026-12-08/` |
| From 2026-12-09, answers and refusals by `gemini-3.5-flash-lite` through Google AI Studio (`--answer-env .env.space`); the judge stays `gpt-oss-120b` on FreeLLMAPI | The FreeLLMAPI daily quota for the answer model ran out at 12 of 31 answers; this key allows 500 requests a day | Waiting for the reset; switching the whole run to another gateway model | A weaker model than 3.6, so scores and refusal rates are not comparable with the 2026-12-08 run. The key is shared with the public demo, so eval days use part of its 500 a day |
| One judge, `gpt-oss-120b`, for every question | Scores stay comparable | Automatic fallback to `gemma-4-31b-it` | A rate limit pauses the run instead of switching |
| Not `gemma-4-31b-it` as judge | Its last 5 spaced test calls on 2026-12-08 all failed (429 or 502) | Gemma for the whole run | Stays on the tighter Groq limit |
| No spreading across providers | No provider-specific model ids; when Groq hit its limit, the other route did not take over | Client-side provider choice | Throughput is limited by Groq |
| Judge calls one at a time | The token limit is shared, so parallel calls only fail sooner | 2-3 questions at once | Slow: rate-limit waits dominate |
| `max_tokens` 2048, 1 generated question for answer relevancy | Fewer tokens and calls | 4096 and 3 | Answer relevancy is noisier |
| Own attribution score and number check | Ragas faithfulness joins all chunks, so it passed a wrong citation | Faithfulness alone | A custom metric, tested on one example |

## Public demo (Streamlit Community Cloud)

| Choice | Why | Rejected | Trade-off |
|---|---|---|---|
| Streamlit Community Cloud, deployed from the GitHub repository | Free and runs Streamlit directly | Hugging Face Spaces: creating a Docker Space on free hardware returned `402`, which requires a PRO subscription (2026-12-09) | The repository must be public; apps sleep after 12 hours without traffic |
| The app builds its index at startup (`bootstrap.ensure_index`), only in demo mode | The host starts without `data/qdrant`; locally the tests and the CLI keep using `ingest` | Committing the index | The first visitor after a start waits while 121 chunks are embedded |
| Host secrets copied into the environment (`demo.export_secrets`) | `Settings` reads environment variables; the copy works even if the host does not export them | Reading `st.secrets` in `Settings` | Only names starting `LLM_`, `LANGFUSE_`, `DEMO_`, `QDRANT_`, `FASTEMBED_` are copied |
| Demo settings in `demo.py`, from `DEMO_*` variables | CLI, tests and local app are unchanged | Fields in `Settings` | A second settings class |
| `DEMO_MODE=1` alone turns on safe limits: 10 questions per session, 2 s cooldown, 400 per day | A forgotten secret cannot leave the demo unlimited; 400 leaves room under the model's 500 per day | No defaults | An explicit `0` is needed to remove a limit |
| Visitors never see exception text; a reference ties the message to a log entry and a Langfuse `error` trace | Error text can name endpoints or quotas | Showing `Type: message` | Support needs the reference |
| Per-session limit, cooldown and one daily counter per process | The Gemini free quota (15 requests a minute, 500 a day) is shared by every visitor | Per-session limits only | A restart resets the counter; reloading gives a new session; a burst of visitors can still reach the per-minute limit and see the quota message |
| Separate Gemini key (project without billing), separate Langfuse key, `LANGFUSE_TRACING_ENVIRONMENT=demo` | A leaked or exhausted demo key cannot affect development; traces can be filtered | Reusing development keys | Two sets of keys to manage |
| Banner states that questions go to Google and into a trace log | Visitors type their own text; the project rule is that only fictional data goes to the LLM | No notice | Wording must be kept true |
| A test scans every file git would commit for key-like text | The repository is public | Trusting `.gitignore` alone | Patterns catch common key formats only |

## Next change to measure
See "Known failures" in `README.md`. Compare each change with `evals/hit_rate.py`.

## Known limits
- `--role` is self-declared. It is a demo control, not authentication.
- BM25 word statistics cover all documents, including restricted ones. Restricted text is never
  returned, but it can slightly change the ranking of allowed documents.
- The corpus is small (40 documents, 121 chunks) and invented. Documents, questions and expected
  answers share one author, so hit rates are optimistic.
- BM25 word statistics also include superseded documents, though their chunks are not returned.
- No relevance cut-off: weak matches still reach the LLM, which must answer `I don't know`.
- Judge scores come from one free-tier model. They are signals to check by hand, not ground truth.
- The access selector in a future UI will also be a demo control.
