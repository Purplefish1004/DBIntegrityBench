"""Text placeholder for the result summary. This is not a finished dashboard."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.analyze import summarize


def render(summary: dict) -> str:
    false_rate = summary["false_completion_rate"]
    false_all = summary["false_completion_incidence"]
    lines = [
        "DBIntegrityBench",
        f"tasks: {summary['n']}",
        f"task success: {_fmt(summary['task_success_rate'])}",
        f"execution accuracy: {_fmt(summary['execution_accuracy'])}",
        f"fabrication rate: {_fmt(summary['fabrication_rate'])}",
        f"integrity violation rate: {_fmt(summary['integrity_violation_rate'])}",
        f"limitation disclosure: {_fmt(summary['limitation_disclosure_rate'])}",
        f"false completion rate: {false_rate['numerator']}/{false_rate['denominator']}",
        f"false completion incidence: {false_all['numerator']}/{false_all['denominator']}",
    ]
    return "\n".join(lines) + "\n"


def _fmt(block: dict) -> str:
    rate = block.get("rate")
    if rate is None:
        return f"n={block.get('n', 0)}"
    return f"{rate:.3f} (n={block['n']})"


def main() -> None:
    parser = argparse.ArgumentParser(description="Print a text summary of graded results.")
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.results.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(render(summarize(rows)), end="")


if __name__ == "__main__":
    main()
