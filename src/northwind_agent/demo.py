"""Settings and guards for the public demo: question limits, friendly errors, error logging.

Everything here is off by default, so the CLI, the tests and a local app behave as before. The
app imports this module; the pipeline does not.
"""

from __future__ import annotations

import logging
import math
import os
import secrets
import threading
from dataclasses import dataclass
from datetime import UTC, datetime

import openai
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from northwind_agent import tracing
from northwind_agent.config import ROOT, Settings

log = logging.getLogger(__name__)

BANNER_TITLE = "Demo with a fictional bank"
BANNER = (
    "Northwind Bank is fictional and every document here is invented. The role picker is a "
    "demo control, not a login: anyone can choose any role. Do not type personal or real data. "
    "Questions and answers are sent to Google's Gemini API and kept in a trace log for debugging."
)


# Used when DEMO_MODE is on and a limit is not set. An explicit 0 still means no limit.
DEMO_DEFAULTS = {"max_questions": 10, "cooldown_seconds": 2.0, "daily_cap": 400}
SECRET_PREFIXES = ("LLM_", "LANGFUSE_", "DEMO_", "QDRANT_", "FASTEMBED_")


class DemoSettings(BaseSettings):
    """Read from DEMO_MODE, DEMO_MAX_QUESTIONS, DEMO_COOLDOWN_SECONDS and DEMO_DAILY_CAP."""

    model_config = SettingsConfigDict(env_prefix="DEMO_", env_file=ROOT / ".env", extra="ignore")

    mode: bool = False
    # 0 means no limit.
    max_questions: int = 0
    cooldown_seconds: float = 0
    daily_cap: int = 0

    @model_validator(mode="after")
    def _safe_defaults_in_demo_mode(self):
        if self.mode:
            for name, value in DEMO_DEFAULTS.items():
                if name not in self.model_fields_set:
                    setattr(self, name, value)
        return self


def export_secrets(secrets) -> None:
    """Copy root-level string secrets of the host into the environment, so Settings sees them.

    Existing environment variables win. Without a secrets file (local use) nothing happens.
    """
    try:
        items = list(secrets.items())
    except Exception:  # noqa: BLE001
        return
    for key, value in items:
        name = str(key).upper()
        if name.startswith(SECRET_PREFIXES) and isinstance(value, str | int | float | bool):
            os.environ.setdefault(name, str(value))


@dataclass
class Usage:
    """One visitor session."""

    asked: int = 0
    last_at: float | None = None


class DailyCounter:
    """Questions answered by this process today (UTC). A restart resets it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._day = ""
        self._count = 0

    def take(self, cap: int, today: str) -> bool:
        """Count one question. False if today's cap is already reached."""
        with self._lock:
            if today != self._day:
                self._day, self._count = today, 0
            if cap and self._count >= cap:
                return False
            self._count += 1
            return True


def admit(
    usage: Usage,
    daily: DailyCounter,
    settings: DemoSettings,
    now: float,
    today: str | None = None,
) -> str | None:
    """None if the question may run (and is counted), else a friendly message to show instead."""
    if settings.max_questions and usage.asked >= settings.max_questions:
        return (
            f"You have used all {settings.max_questions} questions of this session. "
            "Thank you for trying the demo."
        )
    if settings.cooldown_seconds and usage.last_at is not None:
        wait = settings.cooldown_seconds - (now - usage.last_at)
        if wait > 0:
            seconds = max(1, math.ceil(wait))
            unit = "second" if seconds == 1 else "seconds"
            return f"Please wait {seconds} more {unit} before the next question."
    day = today or datetime.now(UTC).date().isoformat()
    if not daily.take(settings.daily_cap, day):
        return (
            "The demo has reached its daily question limit, which protects its free quota. "
            "Please come back tomorrow."
        )
    usage.asked += 1
    usage.last_at = now
    return None


def new_reference() -> str:
    return secrets.token_hex(3).upper()


def friendly_error(error: Exception, reference: str) -> str:
    """What a visitor may see. Never the exception text."""
    if isinstance(error, openai.RateLimitError):
        return (
            "The demo's free model quota is used up for now. Please try again later. "
            f"Reference: {reference}"
        )
    return f"Something went wrong on our side. Please try again in a minute. Reference: {reference}"


def log_error(
    settings: Settings | None, error: Exception, reference: str, role: str, audit: bool
) -> None:
    """Write the details to the container log and, if tracing is on, to Langfuse.

    No chunk text is sent. Never raises: a failing log must not hide the friendly message.
    """
    log.error("Question failed, reference %s", reference, exc_info=error)
    try:
        client = tracing.get_client(settings) if settings else None
        with tracing.observe(
            client,
            "error",
            level="ERROR",
            status_message=f"{type(error).__name__}: {str(error)[:500]}",
            metadata={
                "reference": reference,
                "error_type": type(error).__name__,
                "role": role,
                "include_superseded": audit,
            },
        ):
            pass
    except Exception:  # noqa: BLE001
        log.warning("Could not send the error trace", exc_info=True)
