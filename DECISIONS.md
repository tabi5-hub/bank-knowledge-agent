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

## Open
- Embedding and reranker models. Candidates: `BAAI/bge-small-en-v1.5`, `Qdrant/bm25`,
  `Xenova/ms-marco-MiniLM-L-6-v2`. Decide with measurements.
- Chunking strategy. Candidate: split on markdown headings.
- The access selector in the UI is a demo control, not authentication.
- Langfuse and fastembed may read process environment variables, not `Settings`. Pass values
  explicitly when wiring them.
