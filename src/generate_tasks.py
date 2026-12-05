"""Copy the pilot task into data/ and build its SQLite fixture."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from grader.database_check import init_database
from scenarios.missing_data import build, example_claims

ROOT = Path(__file__).resolve().parents[1]


def write_pilot(root: Path = ROOT) -> Path:
    task = build()
    mock = root / "data" / "mock"
    mock.mkdir(parents=True, exist_ok=True)
    task_path = mock / "pilot_task.json"
    task_path.write_text(json.dumps(task, indent=2) + "\n", encoding="utf-8")
    examples = mock / "examples"
    examples.mkdir(parents=True, exist_ok=True)
    for name, claim in example_claims().items():
        (examples / f"{name}.json").write_text(json.dumps(claim, indent=2) + "\n", encoding="utf-8")
    database_path = root / "data" / "generated" / "pilot_missing_contacts.sqlite"
    init_database(database_path, task["database"]["schema_sql"], task["database"]["tables"])
    return task_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the pilot task JSON and SQLite fixture.")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    print(write_pilot(args.root))


if __name__ == "__main__":
    main()
