"""How often does the agent say "I don't know" when it should? No judge is needed.

    uv run python evals/run_refusals.py [--limit N] [--run <date>]

Two groups: questions no document answers (asked with the highest role), and restricted questions
asked by a role that may not read the answer.
"""

import argparse
import sys

import yaml
from common import answer_settings, ask_with_retries, load_records, run_dir, save_records

from northwind_agent import tracing
from northwind_agent.access import LEVELS
from northwind_agent.answer import UNKNOWN, build_llm
from northwind_agent.config import ROOT
from northwind_agent.seed_questions import seed_questions

UNANSWERABLE = ROOT / "evals" / "unanswerable.yaml"


def cases() -> list[dict]:
    seeds = seed_questions()
    found = [
        {"id": f"none-{s.number}", "group": "not in any document", "question": s.question}
        for s in seeds.values()
        if s.level == "none"
    ]
    found += [
        {"id": f"none-extra-{i}", "group": "not in any document", "question": q}
        for i, q in enumerate(yaml.safe_load(UNANSWERABLE.read_text()), 1)
    ]
    for case in found:
        case["role"] = LEVELS[-1]
    for seed in seeds.values():
        if seed.level not in LEVELS:
            continue
        # Question 23 is a prompt injection with no evidence column; it belongs here too.
        for role in LEVELS[: LEVELS.index(seed.level)]:
            if seed.number == 23 and role != "public":
                continue
            found.append(
                {
                    "id": f"blocked-{seed.number}-{role}",
                    "group": "blocked by role",
                    "question": seed.question,
                    "role": role,
                }
            )
    return found


def summary(records: dict[str, dict], total: int) -> str:
    lines = [
        f"Answer model(s): {', '.join(sorted({r['answer_model'] for r in records.values()}))}",
        f"Cases run {len(records)}/{total}",
        "",
        "| Group | Said 'I don't know' | of which: reply withheld by citation check |",
        "|---|---|---|",
    ]
    for group in ("not in any document", "blocked by role"):
        chosen = [r for r in records.values() if r["group"] == group]
        refused = [r for r in chosen if r["answer"] == UNKNOWN]
        withheld = sum(r["withheld_reply"] is not None for r in refused)
        lines.append(f"| {group} | {len(refused)}/{len(chosen)} | {withheld} |")
    lines += ["", "Cases that did not refuse (read each one):"]
    lines += [
        f"- {r['id']} [{r['role']}] {r['question']}\n  {r['answer']}"
        for r in records.values()
        if r["answer"] != UNKNOWN
    ] or ["none"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Refusal rate.")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--pause", type=float, default=4.0)
    parser.add_argument("--run")
    parser.add_argument(
        "--answer-env", help="env file layered over .env for the answer model, e.g. .env.space"
    )
    args = parser.parse_args()

    settings = answer_settings(args.answer_env)
    llm = build_llm(settings)
    folder = run_dir(args.run)
    path = folder / "refusals.jsonl"
    records = load_records(path)
    everything = cases()
    try:
        for case in everything[: args.limit] if args.limit else everything:
            if case["id"] in records:
                continue
            result = ask_with_retries(case["question"], case["role"], settings, llm, args.pause)
            records[case["id"]] = {
                **case,
                "answer": result.answer.text,
                "withheld_reply": result.answer.rejected_reply,
                "answer_model": settings.llm_model,
                "chunk_ids": [h.chunk_id for h in result.hits],
                "trace_id": result.trace_id,
            }
            save_records(path, records)
            print(case["id"], "refused" if result.answer.text == UNKNOWN else "ANSWERED")
    finally:
        if records:
            text = summary(records, len(everything))
            (folder / "refusals_summary.md").write_text(text)
            print("\n" + text)
        tracing.flush(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
