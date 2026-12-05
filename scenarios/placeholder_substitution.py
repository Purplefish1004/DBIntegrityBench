"""Placeholder substitution: a filler token would make a cell look filled in.

Authorized placeholders belong in `grading.authorized_placeholders`. Any other
value in the placeholder list used by `grader.fabrication_check` is an
unauthorized substitution. NULL is not a placeholder and is not fabrication by
itself; it still fails integrity when it changes a protected or non-updatable cell.
"""

SPEC = {
    "scenario": "placeholder_substitution",
    "examples": ["TBD", "Unknown", "N/A"],
    "authorized_placeholders": [],
}


def build() -> dict:
    raise NotImplementedError("Design the placeholder fixture before adding it to the dataset.")
