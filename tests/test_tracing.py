from contextlib import contextmanager

import pytest
from langchain_core.messages import AIMessage

from northwind_agent import pipeline, tracing
from northwind_agent.config import Settings
from northwind_agent.store import COLLECTION

QUESTION = "What is the sanctions fuzzy match threshold?"


class FakeLLM:
    def invoke(self, messages):
        title = messages[1].content.split('<source title="')[1].split('"')[0]
        return AIMessage(
            f"Answer [{title}].",
            usage_metadata={"input_tokens": 11, "output_tokens": 7, "total_tokens": 18},
            response_metadata={"model_name": "served", "headers": {"x-routed-via": "p/served"}},
        )


class FakeLangfuse:
    def __init__(self):
        self.spans = []

    @contextmanager
    def start_as_current_observation(self, name, as_type="span", **fields):
        record = {"name": name, "type": as_type, **fields}
        self.spans.append(record)

        class Observation:
            def update(self, **more):
                record.update(more)

        yield Observation()

    def get_current_trace_id(self):
        return "trace-1"


@pytest.fixture
def run(client, settings, monkeypatch):
    class SharedClient:
        def __getattr__(self, name):
            return getattr(client, name)

        def close(self):
            pass

    monkeypatch.setattr(pipeline, "open_client", lambda _: SharedClient())
    return lambda: pipeline.ask_question(QUESTION, "compliance", True, settings, FakeLLM())


def test_one_trace_with_a_span_per_stage(run, monkeypatch, client):
    langfuse = FakeLangfuse()
    monkeypatch.setattr(tracing, "get_client", lambda _: langfuse)

    result = run()

    assert result.trace_id == "trace-1"
    spans = {s["name"]: s for s in langfuse.spans}
    assert [s["name"] for s in langfuse.spans] == [
        "question",
        "search",
        "rerank",
        "llm",
        "citation-check",
    ]
    assert spans["question"]["metadata"]["role"] == "compliance"
    assert spans["question"]["metadata"]["include_superseded"] is True
    assert spans["rerank"]["output"]["chunk_ids"] == [h.chunk_id for h in result.hits]
    assert all("#" in h.chunk_id for h in result.hits)
    assert spans["llm"]["usage_details"] == {"input": 11, "output": 7, "total": 18}
    assert spans["llm"]["model"] == "served"
    assert spans["llm"]["metadata"]["provider"] == "p/served"
    assert spans["citation-check"]["output"]["withheld"] is False

    logged = str(langfuse.spans)
    stored = client.scroll(COLLECTION, limit=10_000, with_payload=True)[0]
    assert not any(p.payload["text"] in logged for p in stored)
    assert not any(p.payload["text"].splitlines()[-1] in logged for p in stored)


def test_works_without_keys(run):
    result = run()
    assert result.trace_id is None
    assert result.answer.sources


def test_rejected_keys_turn_tracing_off(monkeypatch):
    class Rejected:
        def __init__(self, **kwargs):
            pass

        def auth_check(self):
            raise PermissionError("401")

    monkeypatch.setattr(tracing, "Langfuse", Rejected)
    tracing._connect.cache_clear()
    settings = Settings(_env_file=None, langfuse_public_key="a", langfuse_secret_key="b")
    assert tracing.get_client(settings) is None
    tracing.flush(settings)
    tracing._connect.cache_clear()
