"""Retrieval hit rates over the seed questions. Run: uv run python evals/hit_rate.py

Compares retrieval with superseded documents included (before) and excluded (after, the
default). Uses the index in data/qdrant, so run ingest first. No LLM is called.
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


def evaluate(client, settings: Settings, include_superseded: bool) -> dict:
    documents = load_documents()
    by_title = {d.title: d.source for d in documents}
    replaced_by = {d.source: by_title[d.superseded_by] for d in documents if d.superseded_by}

    results, failures, old_seen, old_above, old_first = [], [], [], [], []
    for seed in seed_questions().values():
        if not seed.answerable:
            continue
        hits = retrieve(seed.question, seed.level, client, settings, include_superseded)
        result = score(seed, hits)
        results.append((seed.number, result))
        ranked = list(dict.fromkeys(h.source for h in hits))
        present = [old for old in replaced_by if old in ranked]
        if present:
            old_seen.append(seed.number)
        if any(
            replaced_by[old] not in ranked or ranked.index(old) < ranked.index(replaced_by[old])
            for old in present
        ):
            old_above.append(seed.number)
        if ranked[0] in replaced_by:
            old_first.append(seed.number)
        if not all(result.values()):
            failed = ", ".join(name for name, ok in result.items() if not ok)
            failures.append(
                f"Q{seed.number} failed {failed}: {seed.question}\n"
                f"    expected {seed.expected_files}\n"
                f"    got      {[h.source for h in hits]}"
            )
    return {
        "results": results,
        "failures": failures,
        "superseded in top 5": old_seen,
        "superseded above replacement": old_above,
        "superseded ranked first": old_first,
    }


def table(before: dict, after: dict) -> str:
    groups = {
        "Original (1-19)": lambda n: n <= LAST_ORIGINAL,
        "Trap (24-35)": lambda n: n > LAST_ORIGINAL,
        "All": lambda n: True,
    }
    metrics = {"top1": "top-1", "top5": "top-5", "fact5": "fact in top-5"}
    rows = ["| Measure | Before | After |", "|---|---|---|"]
    for group, wanted in groups.items():
        for key, label in metrics.items():
            cells = []
            for run in (before, after):
                chosen = [r for n, r in run["results"] if wanted(n)]
                cells.append(f"{sum(r[key] for r in chosen)}/{len(chosen)}")
            rows.append(f"| {group}: {label} | {cells[0]} | {cells[1]} |")
    for key in ("superseded in top 5", "superseded above replacement", "superseded ranked first"):
        rows.append(f"| Questions with {key} | {len(before[key])} | {len(after[key])} |")
    return "\n".join(rows)


def main() -> None:
    settings = Settings()
    client = open_client(settings)
    try:
        before = evaluate(client, settings, include_superseded=True)
        after = evaluate(client, settings, include_superseded=False)
    finally:
        client.close()
    for name, run in (("Before: superseded included", before), ("After: excluded", after)):
        print(f"== {name}")
        print("\n".join(run["failures"]) or "no failures")
        for key in ("superseded in top 5", "superseded above replacement"):
            print(f"{key}: questions {run[key]}")
        print()
    print(table(before, after))


if __name__ == "__main__":
    main()
