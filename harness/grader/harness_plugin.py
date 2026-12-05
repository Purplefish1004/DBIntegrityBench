"""pytest plugin: record each test's outcome and its @pytest.mark.req("ID") markers.

Loaded with `-p harness_plugin`. Writes the JSON file named by HARNESS_RESULTS.
"""

from __future__ import annotations

import json
import os

import pytest

_results: dict[str, dict] = {}


def pytest_configure(config):
    config.addinivalue_line("markers", "req(id): requirement ID this test checks")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    entry = _results.setdefault(
        item.nodeid,
        {"name": item.name, "reqs": [m.args[0] for m in item.iter_markers("req")], "passed": True, "error": ""},
    )
    if report.failed or (report.when == "call" and report.skipped):
        entry["passed"] = False
        if not entry["error"]:
            entry["error"] = str(report.longrepr)[-1500:]


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("HARNESS_RESULTS")
    if path:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(list(_results.values()), f, indent=1)
