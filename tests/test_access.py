"""No chunk above the asker's role may reach any later stage."""

import pytest
from conftest import seed_questions
from langchain_core.messages import AIMessage

from northwind_agent import retrieve as retrieval
from northwind_agent.access import allowed_levels
from northwind_agent.answer import answer
from northwind_agent.ingest import load_documents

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
    assert len(QUESTIONS) == 23
    allowed = allowed_levels(role)
    forbidden = [d for d in load_documents() if d.access_level not in allowed]
    # The last line of each forbidden body is text that must not appear anywhere.
    forbidden_lines = [d.body.strip().splitlines()[-1] for d in forbidden]
    reranker = RecordingReranker(retrieval.rerank_model(settings))
    monkeypatch.setattr(retrieval, "rerank_model", lambda _: reranker)

    for question in QUESTIONS:
        candidates = retrieval.search_candidates(question, role, client, settings)
        hits = retrieval.retrieve(question, role, client, settings)
        llm = RecordingLLM()
        answer(question, hits, llm)

        assert candidates and hits
        assert {h.access_level for h in candidates + hits} <= set(allowed), question
        assert not any(line in llm.prompt for line in forbidden_lines), question
        assert not any(f'title="{d.title}"' in llm.prompt for d in forbidden), question

    assert reranker.seen
    assert not any(line in text for line in forbidden_lines for text in reranker.seen)


def test_compliance_does_see_compliance_chunks(client, settings):
    # Control: proves the leak test is not passing because restricted chunks are unreachable.
    hits = retrieval.retrieve(
        "What is the sanctions fuzzy match threshold?", "compliance", client, settings
    )
    assert "compliance" in {h.access_level for h in hits}
