"""Score the answerable seed questions.

    uv run --group evals python evals/run_ragas.py --limit 3
    uv run --group evals python evals/run_ragas.py              # resumes where it stopped
    uv run --group evals python evals/run_ragas.py --answers-only
    uv run --group evals python evals/run_ragas.py --probe      # misattribution test only

Results go to evals/results/<date>/. Use --run <date> to continue an earlier day's run.
"""

import argparse
import asyncio
import json
import statistics
import sys

import yaml
from common import answer_settings, ask_with_retries, load_records, run_dir, save_records
from judge import METRICS, Judge, JudgeExhausted

from northwind_agent import tracing
from northwind_agent.answer import UNKNOWN, build_llm
from northwind_agent.config import DOCS_DIR, ROOT, Settings
from northwind_agent.ingest import load_documents, split_document, token_counter
from northwind_agent.seed_questions import seed_questions

REFERENCES = ROOT / "evals" / "references.yaml"
# After the judge exhausts its retries: wait this long, and give up after this many waits
# in a row without a new score, which usually means a daily quota.
WAIT_SECONDS = 600
MAX_IDLE_WAITS = 3


def missing_metrics(record: dict) -> tuple[str, ...]:
    return tuple(
        name for name in METRICS if name not in record["scores"] or name in record["errors"]
    )


async def score_record(judge, record: dict, reference: str, save) -> None:
    """Score whatever is still missing, saving after each metric.

    Scores made with other judge settings are dropped first, so one run never mixes them.
    """
    if record.get("judge_settings") != judge.settings_tag:
        record.update(
            judge=judge.model,
            judge_settings=judge.settings_tag,
            scores={},
            errors={},
            claims=[],
            judge_providers=[],
        )

    before = judge.transport.providers.copy()

    def on_result(name, value, error, claims) -> None:
        nonlocal before
        record["scores"][name] = value
        record["errors"].pop(name, None)
        if error:
            record["errors"][name] = error
        if claims is not None:
            record["claims"] = claims
        used = judge.transport.providers - before
        before = judge.transport.providers.copy()
        record["judge_providers"] = sorted(set(record["judge_providers"]) | set(used))
        save()
        print(f"  Q{record['id']} {name}: {error or value}", flush=True)

    await judge.score(
        record["question"],
        record["answer"],
        reference,
        [tuple(s) for s in record["sources"]],
        only=missing_metrics(record),
        on_result=on_result,
    )


async def score_all(
    judge, records: list[dict], references: dict, save, sleep=asyncio.sleep
) -> bool:
    """False if the judge stayed unavailable. Failed metrics get one more pass."""
    idle = 0
    for _ in range(2):
        for record in records:
            reference = references[int(record["id"])]
            while record.get("judge_settings") != judge.settings_tag or missing_metrics(record):
                count = len(record.get("scores", {}))
                try:
                    await score_record(judge, record, reference, save)
                    break
                except JudgeExhausted:
                    idle = 1 if len(record["scores"]) > count else idle + 1
                    if idle > MAX_IDLE_WAITS:
                        return False
                    print(f"  judge exhausted; waiting {WAIT_SECONDS}s", flush=True)
                    await sleep(WAIT_SECONDS)
    return True


def attach_scores(settings: Settings, records: dict[str, dict]) -> None:
    """Send each score to its trace. Records answered without tracing get a replayed trace."""
    client = tracing.get_client(settings)
    if client is None:
        print("Tracing is off, so no scores were sent to Langfuse.")
        return
    sent = 0
    for record in records.values():
        if not record.get("scores"):
            continue
        if not record.get("trace_id"):
            metadata = {"replayed": True, "role": record["role"], "chunk_ids": record["chunk_ids"]}
            with tracing.observe(
                client, "question", input=record["question"], metadata=metadata
            ) as span:
                span.update(output=record["answer"])
                record["trace_id"] = client.get_current_trace_id()
        for name, value in record["scores"].items():
            if value is None:
                continue
            client.create_score(
                trace_id=record["trace_id"],
                name=name,
                value=value,
                # A fixed id means sending again updates the score instead of duplicating it.
                score_id=f"{record['trace_id']}-{name}",
                comment=f"judge: {record['judge']}",
            )
            sent += 1
    client.flush()
    print(f"Sent {sent} scores to Langfuse.")


def summary(records: dict[str, dict], total: int) -> str:
    scored = [r for r in records.values() if r.get("scores")]
    complete = [r for r in scored if not missing_metrics(r)]
    refused = [r["id"] for r in records.values() if r["answer"] == UNKNOWN]
    judges = sorted({r["judge"] for r in scored})
    lines = [
        f"Answer model(s): {', '.join(sorted({r['answer_model'] for r in records.values()}))}",
        f"Judge: {', '.join(sorted({r['judge_settings'] for r in scored})) or 'none'}",
        f"Questions answered {len(records)}/{total}, fully scored {len(complete)}/{total}",
        f"Answered 'I don't know' on an answerable question: {len(refused)} {refused}",
        "",
        "| Metric | Mean | Questions scored | Below 1.0 |",
        "|---|---|---|---|",
    ]
    for name in METRICS:
        values = {r["id"]: r["scores"][name] for r in scored if r["scores"].get(name) is not None}
        mean = f"{statistics.mean(values.values()):.2f}" if values else "-"
        low = [key for key, value in values.items() if value < 0.999]
        lines.append(f"| {name} | {mean} | {len(values)} | {', '.join(low) or '-'} |")
    flagged = [
        f"Q{r['id']}: {c['numbers_missing']} not in {c['cited']}"
        for r in scored
        for c in r.get("claims", [])
        if c["numbers_missing"]
    ]
    errors = [f"Q{r['id']} {name}: {e}" for r in scored for name, e in r["errors"].items()]
    if len(judges) > 1:
        lines += ["", "WARNING: more than one judge model was used. Means mix their standards."]
    lines += ["", "Number check flags (read each one):", *(flagged or ["none"])]
    lines += ["", "Metric errors:", *(errors or ["none"])]
    providers = sorted({p for r in scored for p in r.get("judge_providers", [])})
    lines += ["", f"Judge served by: {', '.join(providers) or 'unknown'}"]
    return "\n".join(lines) + "\n"


async def run(args) -> int:
    settings = Settings()  # the judge, and Langfuse
    answers = answer_settings(args.answer_env)
    if not (answers.llm_model and settings.judge_model):
        print("Set LLM_MODEL and JUDGE_MODEL in .env", file=sys.stderr)
        return 1
    seeds = [s for s in seed_questions().values() if s.answerable]
    references = yaml.safe_load(REFERENCES.read_text())
    folder = run_dir(args.run)
    path = folder / "ragas.jsonl"
    records = load_records(path)
    llm = build_llm(answers)
    wanted = seeds[: args.limit] if args.limit else seeds

    try:
        # All answers first: only this part opens the search index.
        for seed in wanted:
            key = str(seed.number)
            if key in records:
                continue
            print(f"Q{key} answering", flush=True)
            result = ask_with_retries(seed.question, seed.level, answers, llm, args.pause)
            records[key] = {
                "id": key,
                "question": seed.question,
                "role": seed.level,
                "answer": result.answer.text,
                "withheld_reply": result.answer.rejected_reply,
                "answer_model": answers.llm_model,
                "chunk_ids": [h.chunk_id for h in result.hits],
                "sources": [[h.title, h.text] for h in result.hits],
                "trace_id": result.trace_id,
            }
            save_records(path, records)
        if args.answers_only:
            print(f"Answers saved: {len(records)}/{len(seeds)}")
            tracing.flush(settings)
            return 0
        judge = Judge(settings.judge_model, settings, args.pause)
        judge.transport.log_path = folder / "judge_calls.jsonl"
        chosen = [records[str(seed.number)] for seed in wanted]
        if not await score_all(judge, chosen, references, lambda: save_records(path, records)):
            print("The judge stayed unavailable. Run the same command later to resume.")
    finally:
        if not args.answers_only:
            text = summary(records, len(seeds))
            (folder / "ragas_summary.md").write_text(text)
            print("\n" + text)
            attach_scores(settings, records)
            save_records(path, records)
    return 0


# The sentence from the demo screenshot, and the same facts attributed correctly.
PROBES = {
    "misattributed": "Senior underwriter exceptions may approve scores 600–619 (personal loans) or "
    "640–659 (mortgages) with mitigating factors [Mortgage Underwriting Standard].",
    "corrected": "A senior underwriter may approve personal credit scores from 600 to 619 with "
    "mitigating factors [Consumer Credit Policy]. For mortgages, a senior underwriter may approve "
    "scores from 640 to 659 [Mortgage Underwriting Standard].",
}


async def probe(args) -> int:
    settings = Settings()
    count = token_counter(settings)
    sources = [
        (chunk.title, chunk.text)
        for doc in load_documents(DOCS_DIR)
        if doc.source in ("policy-lending-credit.md", "standard-mortgage-underwriting.md")
        for chunk in split_document(doc, settings, count)
    ]
    judge = Judge(settings.judge_model, settings, args.pause)
    out = {"judge": judge.model}
    for name, answer in PROBES.items():
        scores, errors, claims = await judge.score(
            "What exceptions to the minimum credit score are allowed?",
            answer,
            "",
            sources,
            only=("faithfulness", "attribution"),
        )
        out[name] = {"answer": answer, "scores": scores, "errors": errors, "claims": claims}
        print(name, json.dumps(scores), errors or "")
        for claim in claims:
            print(
                f"  supported={claim['supported']} numbers_missing={claim['numbers_missing']}"
                f" cited={claim['cited']}: {claim['reason'][:160]}"
            )
    out["providers"] = sorted(judge.transport.providers)
    path = run_dir(args.run) / "misattribution_probe.json"
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(f"Saved {path.relative_to(ROOT)}; served by {out['providers']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Ragas and attribution scores.")
    parser.add_argument("--limit", type=int, help="only the first N questions")
    parser.add_argument("--pause", type=float, default=4.0, help="seconds between model calls")
    parser.add_argument("--run", help="results folder name, default today's date")
    parser.add_argument(
        "--answer-env", help="env file layered over .env for the answer model, e.g. .env.space"
    )
    parser.add_argument("--answers-only", action="store_true", help="answer, do not judge")
    parser.add_argument("--probe", action="store_true", help="only the misattribution test")
    args = parser.parse_args()
    return asyncio.run(probe(args) if args.probe else run(args))


if __name__ == "__main__":
    sys.exit(main())
