import pytest

from northwind_agent.retrieve import retrieve
from northwind_agent.seed_questions import seed_questions


@pytest.mark.parametrize("number", [4, 5, 11, 13, 17])
def test_expected_document_is_in_the_top_results(client, settings, number):
    seed = seed_questions()[number]

    hits = retrieve(seed.question, seed.level, client, settings)

    assert len(hits) == settings.top_k
    assert f"{seed.sources}.md" in [h.source for h in hits]
