import asyncio
import sys

import httpx
import pytest
import yaml

from northwind_agent.config import ROOT
from northwind_agent.seed_questions import seed_questions

sys.path.insert(0, str(ROOT / "evals"))


def test_every_answerable_question_has_a_reference():
    references = yaml.safe_load((ROOT / "evals" / "references.yaml").read_text())
    assert set(references) == {s.number for s in seed_questions().values() if s.answerable}


def test_refusal_cases_never_ask_with_a_role_that_may_read_the_answer():
    from run_refusals import cases

    found = cases()
    assert len({c["id"] for c in found}) == len(found)
    seeds = seed_questions()
    levels = ["public", "staff", "compliance"]
    blocked = [c for c in found if c["group"] == "blocked by role"]
    for case in blocked:
        seed = seeds[int(case["id"].split("-")[1])]
        assert levels.index(case["role"]) < levels.index(seed.level)
    assert sum(c["group"] == "not in any document" for c in found) == 15
    assert len(blocked) == 26


@pytest.mark.parametrize("statuses, exhausted", [([429, 502, 200], False), ([429] * 3, True)])
def test_judge_transport_retries_then_gives_up(statuses, exhausted):
    judge = pytest.importorskip("judge", reason="needs: uv run --group evals pytest")
    remaining = list(statuses)

    def handler(request):
        return httpx.Response(remaining.pop(0), headers={"x-routed-via": "p/m"})

    async def no_sleep(seconds):
        pass

    transport = judge.PacedTransport(
        0, retries=2, inner=httpx.MockTransport(handler), sleep=no_sleep
    )

    async def call():
        async with httpx.AsyncClient(transport=transport) as client:
            return await client.get("http://judge.test")

    response = asyncio.run(call())

    assert response.status_code == statuses[-1]
    assert transport.exhausted is exhausted
    assert not remaining
