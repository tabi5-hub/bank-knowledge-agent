import pytest
from langchain_core.messages import AIMessage

from northwind_agent.answer import UNKNOWN, answer, check_citations
from northwind_agent.retrieve import Hit

HITS = [Hit("Fee Schedule", "fee-schedule.md", "public", "Closure is free.", 1.0)]


class FixedLLM:
    def __init__(self, reply):
        self.reply = reply

    def invoke(self, messages):
        return AIMessage(self.reply)


def test_valid_citation_is_kept():
    result = answer("Closure fee?", HITS, FixedLLM("Closure is free [Fee Schedule]."))
    assert result.text == "Closure is free [Fee Schedule]."
    assert [h.source for h in result.sources] == ["fee-schedule.md"]


@pytest.mark.parametrize(
    "reply",
    [
        "Closure is free.",
        "Closure is free [Invented Policy].",
        "Free [Fee Schedule]. Also €5 [Invented Policy].",
    ],
)
def test_missing_or_invented_citation_becomes_unknown(reply):
    result = check_citations(reply, HITS)
    assert (result.text, result.sources, result.rejected_reply) == (UNKNOWN, [], reply)


@pytest.mark.parametrize("reply", ["I don't know", "I don’t know.", " i don't know\n"])
def test_plain_unknown_is_not_flagged(reply):
    result = check_citations(reply, HITS)
    assert (result.text, result.rejected_reply) == (UNKNOWN, None)


def test_no_hits_does_not_call_the_llm():
    assert answer("Anything?", [], llm=None).text == UNKNOWN
