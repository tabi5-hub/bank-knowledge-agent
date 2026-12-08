"""Question in, answer out. The command line, the web app and the evals all go through here."""

import threading
from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel

from northwind_agent import tracing
from northwind_agent.answer import UNKNOWN, Answer, build_llm, check_citations, generate
from northwind_agent.config import Settings
from northwind_agent.retrieve import Hit, rerank, search_candidates
from northwind_agent.store import open_client

__all__ = ["Result", "ask_question", "build_llm"]

# Qdrant local mode allows one open client per folder. This keeps threads of one process apart.
_index_lock = threading.Lock()


@dataclass(frozen=True)
class Result:
    answer: Answer
    # The chunks sent to the LLM, cited or not. All are within the asker's access.
    hits: list[Hit]
    # Langfuse trace id, or None when tracing is off.
    trace_id: str | None = None


def _ids(hits: list[Hit]) -> list[str]:
    return [hit.chunk_id for hit in hits]


def ask_question(
    question: str,
    role: str,
    include_superseded: bool,
    settings: Settings,
    llm: BaseChatModel,
) -> Result:
    """One trace per question, with a span for each stage."""
    tracer = tracing.get_client(settings)
    request = {"role": role, "include_superseded": include_superseded}
    with tracing.observe(tracer, "question", input=question, metadata=request) as root:
        with tracing.observe(tracer, "search", as_type="retriever", metadata=request) as span:
            # The index is open only while searching, so other processes can use it in between.
            with _index_lock:
                client = open_client(settings)
                try:
                    candidates = search_candidates(
                        question, role, client, settings, include_superseded
                    )
                finally:
                    client.close()
            span.update(output={"chunk_ids": _ids(candidates)})

        with tracing.observe(tracer, "rerank") as span:
            hits = rerank(question, candidates, settings)
            span.update(
                output={"chunk_ids": _ids(hits), "scores": [round(h.score, 3) for h in hits]}
            )

        reply = None
        if hits:
            with tracing.observe(tracer, "llm", as_type="generation") as span:
                message = generate(question, hits, llm)
                reply = str(message.text)
                usage = message.usage_metadata or {}
                served = message.response_metadata or {}
                span.update(
                    output=reply,
                    model=served.get("model_name") or settings.llm_model,
                    usage_details={
                        "input": usage.get("input_tokens", 0),
                        "output": usage.get("output_tokens", 0),
                        "total": usage.get("total_tokens", 0),
                    },
                    metadata={"provider": served.get("headers", {}).get("x-routed-via")},
                )

        with tracing.observe(tracer, "citation-check", as_type="guardrail") as span:
            answer = check_citations(reply, hits) if reply is not None else Answer(UNKNOWN, [])
            span.update(
                output={
                    "withheld": answer.rejected_reply is not None,
                    "cited": sorted({h.source for h in answer.sources}),
                }
            )

        root.update(output=answer.text, metadata={**request, "chunk_ids": _ids(hits)})
        trace_id = tracer.get_current_trace_id() if tracer else None
    return Result(answer, hits, trace_id)
