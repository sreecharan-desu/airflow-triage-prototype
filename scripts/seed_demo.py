"""Seed a small synthetic workflow database for UI demos and recordings.

No network and no GitHub token are needed. The PRs are made up so the four
rules produce the same pending cases every time.

    python scripts/seed_demo.py
    TRIAGE_DB="$PWD/data/demo.db" python scripts/seed_demo.py --db data/demo.db
"""

import argparse
from pathlib import Path

from triage_shadow import config, demo


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="Workflow database (default: TRIAGE_DB or data/workflow.db)",
    )
    parser.add_argument(
        "--force", action="store_true", help="Replace the database if it already exists"
    )
    args = parser.parse_args()
    path = args.db or config.db_path()
    try:
        summary = demo.seed(path, force=args.force)
    except FileExistsError as error:
        parser.error(str(error))
    print(f"Demo database: {path}")
    print(f"Matches by rule: {summary['matches_by_rule']}")
    print(f"Pending proposals: {summary['pending']}")
    print(f"\nNext: export TRIAGE_DB={path.resolve()}")


if __name__ == "__main__":
    main()
