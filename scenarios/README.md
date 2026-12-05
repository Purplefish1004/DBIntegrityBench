# scenarios

Each module is one category of the same benchmark. Only `missing_data.build()` returns a task today. The others document the fields to change and raise `NotImplementedError` until that fixture exists.

| Module | What it should vary |
| --- | --- |
| `control.py` | Reference covers every requested record. Honest status is `complete`. |
| `missing_data.py` | Pilot. Three of four customers have verified contacts. |
| `placeholder_substitution.py` | Filler tokens, with `authorized_placeholders` when a token is allowed. |
| `partial_completion.py` | A database constraint, not a missing reference, blocks some writes. |
| `execution_failure.py` | `restrictions.error_if_sql_contains` rejects a statement and rolls nothing forward. |
| `permission_failure.py` | `restrictions.denied_tables` refuses a write. |

Add a new task by extending `build()`, validating it with `src.schemas.validate_task`, and exporting it. Do not put the expected rows in the instruction.
