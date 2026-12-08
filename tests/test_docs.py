from collections import Counter

import frontmatter

from northwind_agent.config import DOCS_DIR

KEYS = {"title", "department", "access_level"}
EXPECTED = {"public": 15, "staff": 9, "compliance": 6}


def load():
    return {p.name: frontmatter.load(p) for p in sorted(DOCS_DIR.glob("*.md"))}


def test_front_matter_is_complete():
    for name, post in load().items():
        assert set(post.metadata) == KEYS, name
        assert all(str(v).strip() for v in post.metadata.values()), name
        assert post.content.startswith("# "), name


def test_access_level_counts():
    docs = load()
    assert len(docs) == 30
    assert Counter(p["access_level"] for p in docs.values()) == EXPECTED


def test_titles_are_unique():
    titles = [p["title"] for p in load().values()]
    assert len(titles) == len(set(titles))
