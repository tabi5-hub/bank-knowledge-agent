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
- Langfuse is not wired yet. It may read process environment variables, not `Settings`.
- The access selector in a future UI will also be a demo control.
