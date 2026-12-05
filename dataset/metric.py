# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Average each reward key on its own. Null trials are counted and skipped."""

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-i", "--input", required=True)
    parser.add_argument("-o", "--output", required=True)
    args = parser.parse_args()
    totals = {}
    counts = {}
    n = 0
    n_missing = 0
    for line in Path(args.input).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        n += 1
        row = json.loads(line)
        if not isinstance(row, dict):
            n_missing += 1
            continue
        for key, value in row.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            totals[key] = totals.get(key, 0.0) + float(value)
            counts[key] = counts.get(key, 0) + 1
    summary = {"n": n, "n_missing": n_missing}
    for key, total in totals.items():
        summary[key] = total / counts[key]
    Path(args.output).write_text(json.dumps(summary) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
