import re
from dataclasses import dataclass

import pytest

from northwind_agent.config import ROOT, Settings
from northwind_agent.ingest import ingest
from northwind_agent.store import open_client


@dataclass(frozen=True)
class SeedQuestion:
    number: int
    question: str
    level: str
    sources: str


def seed_questions() -> dict[int, SeedQuestion]:
    rows = {}
    for line in (ROOT / "evals" / "seed_questions.md").read_text().splitlines():
        if re.match(r"\| \d+ \|", line):
            number, question, level, _, sources = [c.strip() for c in line.strip("|").split("|")]
            rows[int(number)] = SeedQuestion(int(number), question, level, sources)
    return rows


@pytest.fixture(scope="session")
def settings(tmp_path_factory):
    # A throwaway index, so tests never touch or lock data/qdrant.
    return Settings(_env_file=None, qdrant_path=tmp_path_factory.mktemp("qdrant"))


@pytest.fixture(scope="session")
def client(settings):
    client = open_client(settings)
    ingest(client, settings)
    yield client
    client.close()
