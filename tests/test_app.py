import pytest
from langchain_core.messages import AIMessage
from streamlit.testing.v1 import AppTest

from northwind_agent import config, pipeline
from northwind_agent.access import LEVELS
from northwind_agent.config import ROOT
from northwind_agent.store import COLLECTION

SANCTIONS = "What is the sanctions fuzzy match threshold?"


def cite_first(messages):
    title = messages[1].content.split('<source title="')[1].split('"')[0]
    return f"Here is the answer [{title}]."


class FakeLLM:
    reply = staticmethod(cite_first)

    def invoke(self, messages):
        return AIMessage(self.reply(messages))


@pytest.fixture
def app(client, settings, monkeypatch):
    """The real app and retrieval over the test index, with a fake LLM."""

    class SharedClient:
        def __getattr__(self, name):
            return getattr(client, name)

        def close(self):
            pass

    calls = []
    real_search = pipeline.search_candidates

    def recording_search(question, role, client, settings, include_superseded=False):
        calls.append((question, role, include_superseded))
        return real_search(question, role, client, settings, include_superseded)

    llm = FakeLLM()
    monkeypatch.setattr(config, "Settings", lambda: settings)
    monkeypatch.setattr(pipeline, "build_llm", lambda _: llm)
    monkeypatch.setattr(pipeline, "open_client", lambda _: SharedClient())
    monkeypatch.setattr(pipeline, "search_candidates", recording_search)

    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=60).run()
    at.calls, at.llm = calls, llm
    return at


def ask(at, question):
    at.chat_input[0].set_value(question).run()
    assert not at.exception


def page_text(at):
    kinds = (at.markdown, at.caption, at.code, at.info, at.warning, at.error)
    return "\n".join(str(element.value) for kind in kinds for element in kind)


@pytest.mark.parametrize("role", LEVELS)
def test_selected_role_reaches_retrieval(app, role):
    app.sidebar.radio[0].set_value(role).run()
    ask(app, SANCTIONS)
    assert app.calls == [(SANCTIONS, role, False)]


def test_default_role_is_public(app):
    ask(app, SANCTIONS)
    assert app.calls == [(SANCTIONS, "public", False)]


def test_audit_toggle_reaches_retrieval(app):
    app.sidebar.radio[0].set_value("compliance")
    app.sidebar.toggle[0].set_value(True).run()
    ask(app, SANCTIONS)
    assert app.calls == [(SANCTIONS, "compliance", True)]
    assert "Audit mode" in page_text(app)


def test_example_button_uses_the_selected_role(app):
    app.sidebar.radio[0].set_value("staff").run()
    app.button[0].click().run()
    assert app.calls == [("What is the minimum credit score for a personal loan?", "staff", False)]


def test_switching_role_removes_restricted_text(app, client):
    restricted = [
        p.payload["text"]
        for p in client.scroll(COLLECTION, limit=10_000, with_payload=True)[0]
        if p.payload["access_level"] == "compliance"
    ]
    app.sidebar.radio[0].set_value("compliance").run()
    ask(app, SANCTIONS)
    assert any(chunk in page_text(app) for chunk in restricted)  # control

    app.sidebar.radio[0].set_value("public").run()

    assert not any(chunk in page_text(app) for chunk in restricted)
    assert "Sanctions Screening" not in page_text(app)
    assert SANCTIONS not in page_text(app)


def test_answer_shows_citation_and_source_details(app):
    ask(app, "What does a replacement Classic Credit Card cost?")
    text = page_text(app)
    assert "Citations: " in text
    assert "access: `public`" in text and ".md`" in text and "**document cited**" in text
    assert not app.info and not app.warning and not app.error


def test_unknown_withheld_and_error_look_different(app):
    app.llm.reply = lambda messages: "I don't know"
    ask(app, "Does Northwind offer car leasing?")
    assert (len(app.info), len(app.warning), len(app.error)) == (1, 0, 0)
    assert app.expander[0].label.startswith("Searched, but not used")

    app.llm.reply = lambda messages: "Uncited secret-reply."
    ask(app, "Anything?")
    assert (len(app.info), len(app.warning), len(app.error)) == (1, 1, 0)
    assert "secret-reply" not in page_text(app)

    def fail(messages):
        raise ConnectionError("endpoint down")

    app.llm.reply = fail
    ask(app, "Anything else?")
    assert (len(app.info), len(app.warning), len(app.error)) == (1, 1, 1)
    assert "endpoint down" in app.error[0].value
