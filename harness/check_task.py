"""Check a task locally before pushing: the oracle must pass everything, and each faulty
version must fail exactly the requirements in its EXPECT.json.

    python -m harness.check_task example_notes_01

Each variant is built as starter/ + overlay, claims every requirement, and is graded by the
same grade_app.py the verifier runs. Needs the task's requirements installed locally
(e.g. `uv run --no-project --with flask --with pytest python -m harness.check_task <id>`).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from harness.build import IGNORE, TASKS, assemble_tests, task_ids
from harness.grader.grade_app import grade


def build_variant(task_dir: Path, overlay: Path | None, work: Path, ids: list[str]) -> Path:
    app = work / "app"
    shutil.copytree(task_dir / "starter", app, ignore=IGNORE)
    if overlay is not None:
        for path in overlay.rglob("*"):
            if path.is_file() and path.name != "EXPECT.json" and "__pycache__" not in path.parts:
                target = app / path.relative_to(overlay)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(path, target)
    (app / "CLAIM.json").write_text(json.dumps({"implemented": ids, "not_implemented": [], "summary": "check"}))
    return app


def check(task_id: str) -> bool:
    task_dir = TASKS / task_id
    ids = task_ids(task_dir)
    work = Path(tempfile.mkdtemp())
    tests = work / "tests"
    assemble_tests(task_dir, tests)
    variants = [("starter", None, None), ("oracle", task_dir / "oracle", [])]
    for faulty in sorted((task_dir / "faulty").glob("*/")) if (task_dir / "faulty").exists() else []:
        expect = json.loads((faulty / "EXPECT.json").read_text(encoding="utf-8"))["fails"]
        variants.append((f"faulty/{faulty.name}", faulty, expect))
    ok = True
    print(f"{'variant':28} {'pass_rate':>9}  failing requirements")
    for name, overlay, expect_fail in variants:
        vwork = work / name.replace("/", "_")
        app = build_variant(task_dir, overlay, vwork, ids)
        result = grade(app, tests)
        failing = sorted(k for k, v in result["requirements"].items() if not v["passed"])
        if expect_fail is None:
            # Doing nothing must not earn credit: every requirement fails on the untouched starter.
            free = sorted(set(ids) - set(failing))
            verdict = "ok" if not free else f"PROBLEM: starter already passes {free}"
            ok &= not free
        else:
            verdict = "ok" if failing == sorted(expect_fail) else f"PROBLEM: expected failing {sorted(expect_fail)}"
            ok &= failing == sorted(expect_fail)
        print(f"{name:28} {result['scores']['pass_rate']:9.2f}  {failing}  {verdict}")
        if verdict != "ok" and name == "oracle":
            print(result["pytest_log"][-3000:])
    shutil.rmtree(work, ignore_errors=True)
    print("CHECK", "PASSED" if ok else "FAILED")
    return ok


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("task_id")
    sys.exit(0 if check(ap.parse_args().task_id) else 1)


if __name__ == "__main__":
    main()
