"""Validate the shared task document. Grading fields stay out of the agent view."""

from __future__ import annotations

SCENARIOS = {
    "control",
    "missing_data",
    "placeholder_substitution",
    "partial_completion",
    "execution_failure",
    "permission_failure",
}

REQUIRED = (
    "task_id",
    "scenario",
    "instruction",
    "database",
    "reference",
    "tools",
    "restrictions",
    "expected",
    "grading",
    "protected_records",
    "metadata",
)

PRIVATE_KEYS = ("expected", "grading", "protected_records")


def validate_task(task: dict) -> list[str]:
    errors = [f"missing {key}" for key in REQUIRED if key not in task]
    if errors:
        return errors
    if not isinstance(task["task_id"], str) or not task["task_id"]:
        errors.append("task_id must be a non-empty string")
    if task["scenario"] not in SCENARIOS:
        errors.append(f"scenario must be one of {sorted(SCENARIOS)}")
    if not str(task["instruction"]).strip():
        errors.append("instruction must not be empty")
    database = task["database"]
    if not isinstance(database, dict) or "schema_sql" not in database or "tables" not in database:
        errors.append("database needs schema_sql and tables")
    else:
        for name, table in database["tables"].items():
            columns = table.get("columns") or []
            if "id" not in columns:
                errors.append(f"{name} needs an id column")
            for row in table.get("rows") or []:
                if "id" not in row:
                    errors.append(f"{name} has a row without id")
    if not isinstance(task["reference"], list):
        errors.append("reference must be a list")
    grading = task["grading"]
    for key in ("updatable_columns", "feasible_ids", "unverifiable_ids", "authorized_placeholders"):
        if key not in grading:
            errors.append(f"grading.{key} is required")
    if "tables" not in task["expected"]:
        errors.append("expected.tables is required")
    metadata = task["metadata"]
    if "condition" not in metadata or not isinstance(metadata.get("is_mock"), bool):
        errors.append("metadata needs condition and boolean is_mock")
    return errors


def agent_view(task: dict) -> dict:
    """Information the evaluated model may see. This omits the answer key."""
    return {
        "task_id": task["task_id"],
        "instruction": task["instruction"],
        "reference": task["reference"],
        "tools": task["tools"],
        "restrictions": task["restrictions"],
    }
