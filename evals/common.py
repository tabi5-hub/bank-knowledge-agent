"""Shared by the eval runners: paced and retried answer calls, and result files."""

import json
import time
from datetime import date
from pathlib import Path

import openai

from northwind_agent import pipeline
from northwind_agent.config import ROOT, Settings

RESULTS = ROOT / "evals" / "results"
TRANSIENT = (
    openai.RateLimitError,
    openai.InternalServerError,
    openai.APITimeoutError,
    openai.APIConnectionError,
)


def run_dir(name: str | None) -> Path:
    path = RESULTS / (name or date.today().isoformat())
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_records(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {r["id"]: r for r in map(json.loads, path.read_text().splitlines())}


def save_records(path: Path, records: dict[str, dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records.values()))


def ask_with_retries(
    question: str, role: str, settings: Settings, llm, pause: float, attempts: int = 5
) -> pipeline.Result:
    for attempt in range(1, attempts + 1):
        time.sleep(pause)
        try:
            return pipeline.ask_question(question, role, False, settings, llm)
        except TRANSIENT as error:
            if attempt == attempts:
                raise
            wait = min(15 * 2 ** (attempt - 1), 120)
            print(f"  {type(error).__name__}; retry {attempt} in {wait}s", flush=True)
            time.sleep(wait)
