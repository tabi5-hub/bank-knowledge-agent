"""Retrieval hit rates over the seed questions. Run: uv run python evals/hit_rate.py

Uses the index in data/qdrant, so run ingest first. No LLM is called.
"""

from northwind_agent.config import Settings
from northwind_agent.ingest import load_documents
from northwind_agent.retrieve import Hit, retrieve
from northwind_agent.seed_questions import SeedQuestion, seed_questions
from northwind_agent.store import open_client

# Questions up to this number existed before the documents were lengthened.
LAST_ORIGINAL = 23


def normalise(text: str) -> str:
    return " ".join(text.split()).casefold()


def score(seed: SeedQuestion, hits: list[Hit]) -> dict[str, bool]:
    sources = [h.source for h in hits]
    combine = all if seed.needs_every_file else any
    relevant = normalise(" ".join(h.text for h in hits if h.source in seed.expected_files))
    return {
        "top1": sources[0] in seed.expected_files,
        "top5": combine(f in sources for f in seed.expected_files),
        "fact5": all(normalise(part) in relevant for part in seed.evidence_parts),
    }


def main() -> None:
    settings = Settings()
    documents = load_documents()
    by_title = {d.title: d.source for d in documents}
    replaced_by = {d.source: by_title[d.superseded_by] for d in documents if d.superseded_by}

    client = open_client(settings)
    results, old_seen, old_above, old_first = [], [], [], []
    try:
        for seed in seed_questions().values():
            if not seed.answerable:
                continue
            hits = retrieve(seed.question, seed.level, client, settings)
            result = score(seed, hits)
            results.append((seed.number, result))
            ranked = list(dict.fromkeys(h.source for h in hits))
            for old, new in replaced_by.items():
                if old not in ranked:
                    continue
                old_seen.append(seed.number)
                if new not in ranked or ranked.index(old) < ranked.index(new):
                    old_above.append(seed.number)
                if ranked[0] == old:
                    old_first.append(seed.number)
            if not all(result.values()):
                failed = ", ".join(name for name, ok in result.items() if not ok)
                print(f"Q{seed.number} failed {failed}: {seed.question}")
                print(f"    expected {seed.expected_files}")
                print(f"    got      {[h.source for h in hits]}")
    finally:
        client.close()

    print()
    print(f"{'questions':<20}{'top-1':>8}{'top-5':>8}{'fact in top-5':>16}")
    groups = {
        "original (1-19)": [r for n, r in results if n <= LAST_ORIGINAL],
        "trap (24-35)": [r for n, r in results if n > LAST_ORIGINAL],
        "all": [r for _, r in results],
    }
    for name, group in groups.items():
        cells = [f"{sum(r[k] for r in group)}/{len(group)}" for k in ("top1", "top5", "fact5")]
        print(f"{name:<20}{cells[0]:>8}{cells[1]:>8}{cells[2]:>16}")
    print()
    print(f"Superseded document in the top 5: questions {old_seen}")
    print(f"Superseded ranked above its replacement: questions {old_above}")
    print(f"Superseded document ranked first: questions {old_first}")


if __name__ == "__main__":
    main()
