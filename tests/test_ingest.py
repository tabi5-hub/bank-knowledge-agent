import pytest

from northwind_agent.ingest import (
    Document,
    ingest,
    load_documents,
    split_document,
    token_counter,
)
from northwind_agent.store import COLLECTION

REQUIRED = {"title", "department", "access_level", "source", "chunk_index", "text"}


def points(client):
    return client.scroll(COLLECTION, limit=1000, with_payload=True)[0]


def test_every_document_is_indexed_with_metadata(client):
    stored = points(client)
    assert {p.payload["source"] for p in stored} == {d.source for d in load_documents()}
    for point in stored:
        assert set(point.payload) == REQUIRED | {"superseded_by"}
        assert all(str(point.payload[key]) != "" for key in REQUIRED)


def test_superseded_marker_is_on_every_chunk_of_old_documents(client):
    marked = {p.payload["source"]: set() for p in points(client)}
    for point in points(client):
        marked[point.payload["source"]].add(point.payload["superseded_by"])
    assert {source: values for source, values in marked.items() if values != {None}} == {
        "policy-lending-credit-2024.md": {"Consumer Credit Policy"},
        "policy-sanctions-screening-2023.md": {"Sanctions Screening Policy"},
    }


def test_chunks_fit_the_token_limit(client, settings):
    count = token_counter(settings)
    assert all(count(p.payload["text"]) <= settings.chunk_tokens for p in points(client))


def test_reingest_creates_no_duplicates(client, settings):
    before = {p.id for p in points(client)}
    ingest(client, settings)
    assert {p.id for p in points(client)} == before


def test_long_document_splits_with_overlap_and_headings(settings):
    body = "# Long\n\n## Limits\n" + "\n".join(f"Rule {i} applies to accounts." for i in range(200))
    document = Document("long.md", "Long Policy", "Risk", "staff", body)
    count = token_counter(settings)

    chunks = split_document(document, settings, count)

    assert len(chunks) > 1
    assert all(count(c.text) <= settings.chunk_tokens for c in chunks)
    assert all(c.access_level == "staff" and "Limits" in c.text for c in chunks)
    first_lines = set(chunks[0].text.splitlines())
    assert any(line in first_lines for line in chunks[1].text.splitlines() if "Rule" in line)


@pytest.mark.parametrize("level", ["", "secret", "Public"])
def test_invalid_access_level_is_rejected(tmp_path, level):
    (tmp_path / "bad.md").write_text(
        f'---\ntitle: "Bad"\ndepartment: "X"\naccess_level: "{level}"\n---\n\n# Bad\n'
    )
    with pytest.raises(ValueError, match="bad.md"):
        load_documents(tmp_path)
