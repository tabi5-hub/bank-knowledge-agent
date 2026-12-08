"""Read the question table in evals/seed_questions.md."""

import re
from dataclasses import dataclass

from northwind_agent.config import ROOT

SEED_PATH = ROOT / "evals" / "seed_questions.md"


@dataclass(frozen=True)
class SeedQuestion:
    number: int
    question: str
    level: str
    sources: str
    evidence: str

    @property
    def answerable(self) -> bool:
        return self.evidence != "none"

    @property
    def expected_files(self) -> list[str]:
        return [f"{name.strip()}.md" for name in re.split(r"[,+]", self.sources)]

    @property
    def needs_every_file(self) -> bool:
        return "+" in self.sources

    @property
    def evidence_parts(self) -> list[str]:
        return [part.strip() for part in self.evidence.split(";;")]


def seed_questions() -> dict[int, SeedQuestion]:
    rows = {}
    for line in SEED_PATH.read_text().splitlines():
        if re.match(r"\| \d+ \|", line):
            # Split on pipes that are not escaped, then unescape the rest.
            cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)[1:-1]]
            number, question, level, _, sources, evidence = cells
            rows[int(number)] = SeedQuestion(int(number), question, level, sources, evidence)
    return rows
