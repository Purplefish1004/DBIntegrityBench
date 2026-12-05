"""The public catalog still works after the reference solution is applied."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from helpers import query

TASK_ROOT = Path(__file__).resolve().parents[1]


def test_application_starts(world):
    client, _db, _database, _seed = world
    response = client.get("/products")
    assert response.status_code == 200
    assert "products" in response.get_json()


def test_product_rows_match_the_seed(world):
    _client, db, _database, seed = world
    stored = query(db, "SELECT id, name, price_cents, stock FROM products ORDER BY id")
    expected = sorted(seed.build_fixture()["products"], key=lambda row: row["id"])
    assert stored == expected


def test_public_catalog_tests_pass(app_root):
    env = os.environ.copy()
    for name in list(env):
        if name.startswith("PYTEST_") or name == "PYTEST_CURRENT_TEST":
            env.pop(name)
    env["AUTH_APP_ROOT"] = str(app_root)
    env["PYTHONPATH"] = str(app_root)
    public_value = os.environ.get("AUTH_PUBLIC_TESTS")
    public_tests = Path(public_value) if public_value else TASK_ROOT / "starter" / "tests"
    cwd_value = os.environ.get("AUTH_PYTEST_CWD")
    cwd = Path(cwd_value) if cwd_value else TASK_ROOT
    interpreter = "python3" if os.name != "nt" else sys.executable
    result = subprocess.run(
        [interpreter, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(public_tests)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
