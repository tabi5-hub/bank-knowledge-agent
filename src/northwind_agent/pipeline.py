"""Question in, answer out. The command line and the web app both go through here."""

import threading
from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel

from northwind_agent.answer import Answer, answer, build_llm
from northwind_agent.config import Settings
from northwind_agent.retrieve import Hit, retrieve
from northwind_agent.store import open_client

__all__ = ["Result", "ask_question", "build_llm"]

# Qdrant local mode allows one open client per folder. This keeps threads of one process apart.
_index_lock = threading.Lock()


@dataclass(frozen=True)
class Result:
    answer: Answer
    # The chunks sent to the LLM, cited or not. All are within the asker's access.
    hits: list[Hit]


def ask_question(
    question: str,
    role: str,
    include_superseded: bool,
    settings: Settings,
    llm: BaseChatModel,
) -> Result:
    # The index is open only while searching, so other processes can use it in between.
    with _index_lock:
        client = open_client(settings)
        try:
            hits = retrieve(question, role, client, settings, include_superseded)
        finally:
            client.close()
    return Result(answer(question, hits, llm), hits)
