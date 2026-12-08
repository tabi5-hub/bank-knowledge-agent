"""Does each claim follow from the document it cites, not just from any retrieved document?

This file splits an answer into cited claims and runs the exact number check. The judged check
lives in evals/, because it needs an LLM.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

CITATION = re.compile(r"\[([^\[\]]+)\]")
_LIST_MARKER = re.compile(r"^\s*(?:[-*•]|\d+\.)\s+", re.MULTILINE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


@dataclass(frozen=True)
class Claim:
    text: str
    titles: tuple[str, ...]


def split_claims(answer: str) -> list[Claim]:
    """The text before each citation is the claim it supports. Adjacent citations share a claim."""
    claims: list[Claim] = []
    end = 0
    for match in CITATION.finditer(answer):
        text = _LIST_MARKER.sub("", answer[end : match.start()]).strip(" \n\t.;,:*")
        title = match.group(1).strip()
        if text:
            claims.append(Claim(text, (title,)))
        elif claims:
            claims[-1] = Claim(claims[-1].text, (*claims[-1].titles, title))
        end = match.end()
    return claims


def _numbers(text: str) -> set[Decimal]:
    # "€10.00" equals "€10", and "€5,000" equals "5000".
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return {Decimal(n.replace(",", ".")).normalize() for n in _NUMBER.findall(text)}


def missing_numbers(claim: Claim, sources: list[tuple[str, str]]) -> list[str]:
    """Numbers in the claim that no supplied chunk of a cited document contains.

    `sources` is (title, chunk text) pairs. A computed figure is also reported, so treat a
    result as a flag to read, not proof of an error.
    """
    cited = " ".join(text for title, text in sources if title in claim.titles)
    text = _LIST_MARKER.sub("", claim.text)
    return sorted(f"{n:f}" for n in _numbers(text) - _numbers(cited))
