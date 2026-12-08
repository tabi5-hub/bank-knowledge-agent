from collections import Counter

import frontmatter
import yaml

from northwind_agent.access import LEVELS
from northwind_agent.config import DOCS_DIR, ROOT
from northwind_agent.seed_questions import seed_questions

KEYS = {"title", "department", "access_level"}
EXPECTED = {"public": 19, "staff": 12, "compliance": 9}
FACTS = yaml.safe_load((ROOT / "evals" / "facts.yaml").read_text())


def load():
    return {p.stem: frontmatter.load(p) for p in sorted(DOCS_DIR.glob("*.md"))}


def normalise(text):
    return " ".join(text.split()).casefold()


def test_front_matter_is_complete():
    for name, post in load().items():
        assert set(post.metadata) - {"superseded_by"} == KEYS, name
        assert all(str(v).strip() for v in post.metadata.values()), name
        body = post.content.removeprefix("# ")
        assert body != post.content, name


def test_access_level_counts():
    docs = load()
    assert len(docs) == 40
    assert Counter(p["access_level"] for p in docs.values()) == EXPECTED


def test_titles_are_unique():
    titles = [p["title"] for p in load().values()]
    assert len(titles) == len(set(titles))


def test_documents_are_600_to_1200_words():
    for name, post in load().items():
        words = sum(any(c.isalnum() for c in word) for word in post.content.split())
        assert 600 <= words <= 1200, (name, words)


def test_every_recorded_fact_is_still_present():
    docs = load()
    assert set(FACTS) == set(docs)
    missing = [
        (name, fact)
        for name, facts in FACTS.items()
        for fact in facts
        if normalise(fact) not in normalise(docs[name].content)
    ]
    assert not missing


def test_seed_evidence_exists_in_the_expected_documents():
    docs = load()
    for seed in seed_questions().values():
        if not seed.answerable:
            continue
        text = normalise(" ".join(docs[f.removesuffix(".md")].content for f in seed.expected_files))
        for part in seed.evidence_parts:
            assert normalise(part) in text, (seed.number, part)


def test_restricted_wording_is_not_repeated_in_lower_level_documents():
    """Catches copied phrases only, not paraphrases of restricted content."""
    docs = load()
    rank = {name: LEVELS.index(post["access_level"]) for name, post in docs.items()}
    # Short or generic phrases that legitimately appear at several levels.
    generic = {"+000 800 0100", "7 business days", "up to 80%", "every 6 months"}
    leaks = [
        (source, other, fact)
        for source, facts in FACTS.items()
        for fact in facts
        if rank[source] > 0 and fact not in generic
        for other, post in docs.items()
        if rank[other] < rank[source] and normalise(fact) in normalise(post.content)
    ]
    assert not leaks
