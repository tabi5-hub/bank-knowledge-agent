"""Command line: uv run python -m northwind_agent.ask "question" --role staff"""

import argparse
import sys

from northwind_agent.access import LEVELS
from northwind_agent.answer import answer, build_llm
from northwind_agent.config import Settings
from northwind_agent.retrieve import IndexMissingError, retrieve
from northwind_agent.store import open_client


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask the Northwind Bank knowledge agent.")
    parser.add_argument("question")
    # A demo control, not authentication: anyone running this can pick any role.
    parser.add_argument("--role", choices=LEVELS, default="public")
    parser.add_argument(
        "--include-superseded",
        action="store_true",
        help="also search replaced documents, for audits",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    try:
        llm = build_llm(settings)
        client = open_client(settings)
        try:
            hits = retrieve(args.question, args.role, client, settings, args.include_superseded)
        finally:
            client.close()
        result = answer(args.question, hits, llm)
    except IndexMissingError as error:
        print(error, file=sys.stderr)
        return 1
    except Exception as error:  # show one line, not a traceback, for endpoint and setup errors
        print(f"Error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1

    print(result.text)
    if result.sources:
        print("\nSources:")
        for hit in result.sources:
            old = f" [superseded by {hit.superseded_by}]" if hit.superseded_by else ""
            print(f"- {hit.title} ({hit.source}){old}")
    if result.rejected_reply is not None:
        print("(The model's reply was withheld: it failed the citation check.)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
