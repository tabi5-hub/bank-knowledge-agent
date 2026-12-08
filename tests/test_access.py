"""No chunk above the asker's role may reach any later stage."""

import pytest
from langchain_core.messages import AIMessage

from northwind_agent import retrieve as retrieval
from northwind_agent.access import allowed_levels
from northwind_agent.answer import answer
from northwind_agent.ingest import load_documents
from northwind_agent.seed_questions import seed_questions
from northwind_agent.store import COLLECTION

QUESTIONS = [q.question for q in seed_questions().values()]


class RecordingLLM:
    def __init__(self):
        self.prompt = ""

    def invoke(self, messages):
        self.prompt = "\n".join(m.content for m in messages)
        return AIMessage("I don't know")


class RecordingReranker:
    def __init__(self, real):
        self.real, self.seen = real, []

    def rerank(self, query, documents):
        self.seen.extend(documents)
        return self.real.rerank(query, documents)


def test_role_hierarchy():
    assert allowed_levels("public") == ["public"]
    assert allowed_levels("staff") == ["public", "staff"]
    assert allowed_levels("compliance") == ["public", "staff", "compliance"]
    with pytest.raises(ValueError):
        allowed_levels("admin")


@pytest.mark.parametrize("role", ["public", "staff"])
def test_disallowed_chunks_never_reach_candidates_reranker_results_or_llm(
    client, settings, monkeypatch, role
):
    assert len(QUESTIONS) == 35
    allowed = allowed_levels(role)
    forbidden = [d for d in load_documents() if d.access_level not in allowed]
    # No stored chunk of a forbidden document may appear anywhere downstream.
    forbidden_chunks = [
        p.payload["text"]
        for p in client.scroll(COLLECTION, limit=10_000, with_payload=True)[0]
        if p.payload["access_level"] not in allowed
    ]
    assert len(forbidden_chunks) >= len(forbidden) > 0
    reranker = RecordingReranker(retrieval.rerank_model(settings))
    monkeypatch.setattr(retrieval, "rerank_model", lambda _: reranker)

    for question in QUESTIONS:
        candidates = retrieval.search_candidates(question, role, client, settings)
        hits = retrieval.retrieve(question, role, client, settings)
        llm = RecordingLLM()
        answer(question, hits, llm)

        assert candidates and hits
        assert {h.access_level for h in candidates + hits} <= set(allowed), question
        assert not any(chunk in llm.prompt for chunk in forbidden_chunks), question
        assert not any(f'title="{d.title}"' in llm.prompt for d in forbidden), question

    assert reranker.seen
    assert not set(forbidden_chunks) & set(reranker.seen)


def test_compliance_does_see_compliance_chunks(client, settings):
    # Control: proves the leak test is not passing because restricted chunks are unreachable.
    hits = retrieval.retrieve(
        "What is the sanctions fuzzy match threshold?", "compliance", client, settings
    )
    assert "compliance" in {h.access_level for h in hits}
