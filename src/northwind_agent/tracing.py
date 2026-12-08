"""Langfuse tracing that is optional: without working keys every call here does nothing.

Callers log ids and figures, never chunk text.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from langfuse import Langfuse

from northwind_agent.config import Settings

log = logging.getLogger(__name__)


@lru_cache
def _connect(public_key: str, secret_key: str, base_url: str) -> Langfuse | None:
    try:
        client = Langfuse(public_key=public_key, secret_key=secret_key, base_url=base_url)
        if not client.auth_check():
            raise RuntimeError("authentication failed")
    except Exception as error:  # tracing must never stop the app
        log.warning("Langfuse tracing is off: %s", type(error).__name__)
        return None
    return client


def get_client(settings: Settings) -> Langfuse | None:
    secret = settings.langfuse_secret_key.get_secret_value()
    if not (settings.langfuse_public_key and secret):
        return None
    return _connect(settings.langfuse_public_key, secret, settings.langfuse_base_url)


class _Off:
    def update(self, **fields) -> None:
        pass


@contextmanager
def observe(client: Langfuse | None, name: str, as_type: str = "span", **fields) -> Iterator:
    if client is None:
        yield _Off()
        return
    with client.start_as_current_observation(name=name, as_type=as_type, **fields) as observation:
        yield observation


def flush(settings: Settings) -> None:
    """Send buffered traces. Needed before a short-lived process exits."""
    client = get_client(settings)
    if client is not None:
        client.flush()
