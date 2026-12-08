import pytest
from langchain_core.messages import AIMessage

from northwind_agent import ask, pipeline
from northwind_agent.access import LEVELS
from northwind_agent.answer import build_messages
from northwind_agent.retrieve import retrieve, search_candidates
from northwind_agent.seed_questions import seed_questions

SANCTIONS = "What is the sanctions fuzzy match threshold?"
OLD_SANCTIONS = "policy-sanctions-screening-2023.md"
OLD_CREDIT = "policy-lending-credit-2024.md"


@pytest.mark.parametrize("role", LEVELS)
def test_superseded_chunks_are_excluded_by_default(client, settings, role):
    for seed in seed_questions().values():
        candidates = search_candidates(seed.question, role, client, settings)
        hits = retrieve(seed.question, role, client, settings)
        assert candidates and hits
        assert not any(h.superseded_by for h in candidates + hits), seed.number


def test_audit_option_returns_superseded_documents(client, settings):
    hits = retrieve(SANCTIONS, "compliance", client, settings, include_superseded=True)
    old = [h for h in hits if h.source == OLD_SANCTIONS]
    assert old
    assert all(h.superseded_by == "Sanctions Screening Policy" for h in old)


def test_audit_option_does_not_widen_access(client, settings):
    staff = search_candidates(SANCTIONS, "staff", client, settings, include_superseded=True)
    public = search_candidates(SANCTIONS, "public", client, settings, include_superseded=True)
    assert {h.access_level for h in staff} <= {"public", "staff"}
    assert {h.access_level for h in public} == {"public"}
    assert OLD_SANCTIONS not in {h.source for h in staff + public}
    # Staff do get the superseded document of their own level.
    credit = search_candidates(
        "What is the minimum credit score?", "staff", client, settings, include_superseded=True
    )
    assert OLD_CREDIT in {h.source for h in credit}


def test_prompt_marks_every_superseded_chunk(client, settings):
    hits = retrieve(SANCTIONS, "compliance", client, settings, include_superseded=True)
    prompt = build_messages(SANCTIONS, hits)[1].content
    marked = prompt.count('superseded_by="Sanctions Screening Policy"')
    assert marked == sum(bool(h.superseded_by) for h in hits) > 0


@pytest.mark.parametrize("flag", [[], ["--include-superseded"]])
def test_cli_flag_controls_and_labels_old_sources(client, settings, monkeypatch, capsys, flag):
    class CiteEverything:
        def invoke(self, messages):
            titles = [
                line.split('"')[1]
                for line in messages[1].content.splitlines()
                if line.startswith("<source ")
            ]
            return AIMessage(" ".join(f"[{title}]" for title in titles))

    class OpenClient:
        # The test index stays open for other tests.
        def __getattr__(self, name):
            return getattr(client, name)

        def close(self):
            pass

    monkeypatch.setattr(ask, "Settings", lambda: settings)
    monkeypatch.setattr(ask, "build_llm", lambda _: CiteEverything())
    monkeypatch.setattr(pipeline, "open_client", lambda _: OpenClient())

    assert ask.main([SANCTIONS, "--role", "compliance", *flag]) == 0

    output = capsys.readouterr().out
    assert ("[superseded by Sanctions Screening Policy]" in output) == bool(flag)
    assert (OLD_SANCTIONS in output) == bool(flag)
