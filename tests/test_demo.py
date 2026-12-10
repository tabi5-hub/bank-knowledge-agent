import logging

import httpx
import openai
import pytest

from northwind_agent import demo, tracing
from northwind_agent.config import Settings


def limits(**kwargs):
    return demo.DemoSettings(_env_file=None, **kwargs)


def test_nothing_is_limited_by_default():
    usage, daily = demo.Usage(), demo.DailyCounter()
    for second in range(50):
        assert demo.admit(usage, daily, limits(), now=float(second)) is None


def test_session_limit_counts_only_accepted_questions():
    usage, daily = demo.Usage(), demo.DailyCounter()
    settings = limits(max_questions=2)
    assert demo.admit(usage, daily, settings, now=0) is None
    assert demo.admit(usage, daily, settings, now=1) is None
    assert "used all 2 questions" in demo.admit(usage, daily, settings, now=2)
    assert usage.asked == 2


def test_cooldown_shows_the_seconds_left_and_then_allows_again():
    usage, daily = demo.Usage(), demo.DailyCounter()
    settings = limits(cooldown_seconds=5)
    assert demo.admit(usage, daily, settings, now=100) is None
    assert "wait 3 more seconds" in demo.admit(usage, daily, settings, now=102)
    assert "wait 1 more second before" in demo.admit(usage, daily, settings, now=104.2)
    assert "wait 1 more second before" in demo.admit(usage, daily, settings, now=104.9)
    assert usage.asked == 1  # the refused question did not count
    assert demo.admit(usage, daily, settings, now=105) is None


def test_daily_cap_is_shared_by_sessions_and_resets_the_next_day():
    daily, settings = demo.DailyCounter(), limits(daily_cap=2)
    first, second, third = demo.Usage(), demo.Usage(), demo.Usage()
    assert demo.admit(first, daily, settings, 0, today="2026-12-09") is None
    assert demo.admit(second, daily, settings, 0, today="2026-12-09") is None
    assert "daily question limit" in demo.admit(third, daily, settings, 0, today="2026-12-09")
    assert third.asked == 0
    assert demo.admit(third, daily, settings, 0, today="2026-12-10") is None


def test_settings_come_from_environment_variables(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setenv("DEMO_MAX_QUESTIONS", "10")
    monkeypatch.setenv("DEMO_COOLDOWN_SECONDS", "5")
    monkeypatch.setenv("DEMO_DAILY_CAP", "150")
    settings = demo.DemoSettings(_env_file=None)
    assert (settings.mode, settings.max_questions) == (True, 10)
    assert (settings.cooldown_seconds, settings.daily_cap) == (5, 150)


def test_visitor_message_never_contains_the_exception_text():
    error = ConnectionError("secret endpoint http://10.0.0.5 down")
    message = demo.friendly_error(error, "ABC123")
    assert "ABC123" in message and "10.0.0.5" not in message and "ConnectionError" not in message


def test_quota_errors_get_their_own_message():
    response = httpx.Response(429, request=httpx.Request("POST", "http://llm.test"))
    error = openai.RateLimitError("quota for project 12345", response=response, body=None)
    message = demo.friendly_error(error, "ABC123")
    assert "quota is used up" in message and "12345" not in message


class FakeLangfuse:
    def __init__(self):
        self.spans = []

    def start_as_current_observation(self, name, as_type="span", **fields):
        from contextlib import contextmanager

        @contextmanager
        def manager():
            self.spans.append({"name": name, **fields})
            yield object()

        return manager()


def test_error_details_go_to_the_trace_without_chunk_text(monkeypatch, caplog):
    langfuse = FakeLangfuse()
    monkeypatch.setattr(tracing, "get_client", lambda _: langfuse)
    error = RuntimeError("x" * 900)
    with caplog.at_level(logging.ERROR):
        demo.log_error(Settings(_env_file=None), error, "ABC123", "staff", True)
    (span,) = langfuse.spans
    assert span["name"] == "error" and span["level"] == "ERROR"
    assert span["metadata"] == {
        "reference": "ABC123",
        "error_type": "RuntimeError",
        "role": "staff",
        "include_superseded": True,
    }
    assert len(span["status_message"]) < 530
    assert "ABC123" in caplog.text


def test_logging_works_without_tracing_and_never_raises(monkeypatch):
    demo.log_error(
        Settings(_env_file=None, langfuse_public_key=""), ValueError("x"), "A", "public", False
    )
    demo.log_error(None, ValueError("x"), "B", "public", False)

    def broken(_):
        raise OSError("network")

    monkeypatch.setattr(tracing, "get_client", broken)
    demo.log_error(Settings(_env_file=None), ValueError("x"), "C", "public", False)


@pytest.mark.parametrize("value", ["", "0"])
def test_zero_means_unlimited(value):
    assert limits(max_questions=int(value or 0)).max_questions == 0


def test_demo_mode_alone_turns_on_safe_limits(monkeypatch):
    settings = demo.DemoSettings(_env_file=None, mode=True)
    assert (settings.max_questions, settings.cooldown_seconds, settings.daily_cap) == (10, 2.0, 400)


def test_an_explicit_value_beats_the_demo_default_even_zero():
    settings = demo.DemoSettings(_env_file=None, mode=True, max_questions=3, daily_cap=0)
    assert (settings.max_questions, settings.daily_cap, settings.cooldown_seconds) == (3, 0, 2.0)


def test_host_secrets_reach_the_environment_without_overriding(monkeypatch):
    import os

    # A private copy, so nothing set here outlives the test.
    monkeypatch.setattr(os, "environ", {"LLM_MODEL": "already-set"})
    demo.export_secrets(
        {
            "LLM_API_KEY": "k",
            "LLM_MODEL": "from-secrets",
            "OTHER_THING": "x",
            "demo_mode": True,  # TOML: DEMO_MODE = true
            "DEMO_DAILY_CAP": 400,
            "NESTED": {"a": "b"},
        }
    )
    assert os.environ == {
        "LLM_MODEL": "already-set",
        "LLM_API_KEY": "k",
        "DEMO_MODE": "True",
        "DEMO_DAILY_CAP": "400",
    }


def test_no_secrets_file_is_not_an_error():
    class Missing:
        def items(self):
            raise FileNotFoundError("no secrets.toml")

    demo.export_secrets(Missing())
