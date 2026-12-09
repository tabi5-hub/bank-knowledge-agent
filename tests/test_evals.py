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


def test_a_stopped_run_resumes_without_repeating_finished_metrics():
    pytest.importorskip("ragas", reason="needs: uv run --group evals pytest")
    from collections import Counter

    from judge import METRICS, JudgeExhausted
    from run_ragas import score_all

    class FakeJudge:
        model, settings_tag = "fake", "fake v1"

        def __init__(self, fail_after=None):
            self.transport = type("T", (), {"providers": Counter()})()
            self.fail_after, self.asked = fail_after, []

        async def score(self, question, answer, reference, sources, only, on_result):
            for name in only:
                if self.fail_after is not None and len(self.asked) >= self.fail_after:
                    raise JudgeExhausted(self.model)
                self.asked.append(name)
                on_result(name, 1.0, None, [] if name == "attribution" else None)

    async def no_sleep(seconds):
        pass

    record = {"id": "1", "question": "q", "answer": "a", "sources": [], "judge_settings": "old"}
    saves = []

    def run(judge):
        return asyncio.run(
            score_all(judge, [record], {1: "r"}, lambda: saves.append(1), sleep=no_sleep)
        )

    stopped = FakeJudge(fail_after=2)
    assert run(stopped) is False
    assert stopped.asked == list(METRICS[:2])
    assert len(saves) == 2

    resumed = FakeJudge()
    assert run(resumed) is True
    assert resumed.asked == list(METRICS[2:])
    assert set(record["scores"]) == set(METRICS)


def test_answer_settings_layer_an_env_file_over_the_default_one(tmp_path, monkeypatch):
    import common
    from common import answer_settings

    (tmp_path / ".env").write_text("LLM_MODEL=judge-side\nLLM_API_KEY=main\nJUDGE_MODEL=judge\n")
    (tmp_path / ".env.answers").write_text("LLM_MODEL=answer-side\nLLM_API_KEY=other\n")
    for name in ("LLM_MODEL", "LLM_API_KEY", "JUDGE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(common, "ROOT", tmp_path)

    answers = answer_settings(".env.answers")

    assert answers.llm_model == "answer-side"
    assert answers.llm_api_key.get_secret_value() == "other"
    assert answers.judge_model == "judge"  # not overridden
