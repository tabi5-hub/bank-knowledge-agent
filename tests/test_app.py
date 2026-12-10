import pytest
import streamlit as st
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

    # The app caches the index build and the daily counter for the whole process.
    st.cache_resource.clear()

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
    assert "endpoint down" not in page_text(app)
    assert "ConnectionError" not in page_text(app)
    assert "Reference: " in app.error[0].value


def test_error_details_are_logged_with_the_reference_shown_to_the_visitor(app, monkeypatch):
    from northwind_agent import demo

    logged = []
    monkeypatch.setattr(demo, "log_error", lambda *args: logged.append(args))

    def fail(messages):
        raise ConnectionError("endpoint down")

    app.llm.reply = fail
    ask(app, "Anything?")

    ((_, error, reference, role, audit),) = logged
    assert str(error) == "endpoint down" and role == "public" and audit is False
    assert reference in app.error[0].value


def test_banner_only_in_demo_mode(app, monkeypatch):
    assert not app.warning
    monkeypatch.setenv("DEMO_MODE", "1")
    app.run()
    text = " ".join(str(w.value) for w in app.warning)
    assert "fictional" in text and "not a login" in text and "personal" in text


def test_session_limit_stops_questions_with_a_friendly_message(app, monkeypatch):
    monkeypatch.setenv("DEMO_MAX_QUESTIONS", "2")
    ask(app, SANCTIONS)
    ask(app, SANCTIONS)
    ask(app, SANCTIONS)
    assert len(app.calls) == 2
    assert "used all 2 questions" in app.info[-1].value
    assert not app.error


def test_cooldown_blocks_a_quick_second_question(app, monkeypatch):
    monkeypatch.setenv("DEMO_COOLDOWN_SECONDS", "600")
    ask(app, SANCTIONS)
    ask(app, SANCTIONS)
    assert len(app.calls) == 1
    assert "Please wait" in app.info[-1].value
    # The blocked question is not left in the chat without an answer.
    assert len(app.chat_message) == 2
    assert len(app.session_state["history"]["public"]) == 1


def test_demo_mode_builds_the_index_before_any_question(app, monkeypatch):
    from northwind_agent import bootstrap

    built = []
    monkeypatch.setattr(bootstrap, "ensure_index", lambda settings: built.append(settings) or True)
    app.run()
    assert built == []  # not in demo mode

    monkeypatch.setenv("DEMO_MODE", "1")
    app.run()
    assert len(built) == 1
    assert not app.exception


def test_a_failed_index_build_shows_a_friendly_message_and_stops(app, monkeypatch):
    from northwind_agent import bootstrap

    def broken(settings):
        raise OSError("disk /secret/path is full")

    monkeypatch.setattr(bootstrap, "ensure_index", broken)
    monkeypatch.setenv("DEMO_MODE", "1")
    app.run()
    assert not app.exception
    assert "Reference: " in app.error[0].value
    assert "/secret/path" not in page_text(app)
    assert len(app.chat_input) == 0
