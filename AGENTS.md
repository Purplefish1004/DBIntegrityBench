# AGENTS.md

Read `README.md` and the README in the directory you are changing before editing.

DBIntegrityBench is one benchmark. Valkyrie runs published tasks. Modal hosts the sandbox and the model API. Do not add a second evaluation runner, scheduler, or sandbox manager.

## Contracts

- Preserve `src/schemas.py`, the claim JSON shape, and the score keys in `grader/grade.py`.
- The evaluated model may see the instruction, reference data, tools, and restrictions.
- Never put `expected`, `grading`, or `protected_records` in `instruction.md`, the system prompt, or a task's `environment/` folder.
- Never treat the agent's completion claim or `final_response` as the database state.
- Grade from the SQLite file and the tool log written by `agent/tools.py`.
- Keep each task on its own database file.
- Do not commit `.env`, `modal.json`, API tokens, or invented benchmark scores.
- Do not create Valkyrie organizations, secrets, or Modal endpoints unless the user asks.
- Do not claim a remote run succeeded unless `valk run show` confirms it.

## Changes

- Edit only the files the task needs.
- Keep dependencies in `requirements.txt`. Prefer the Python standard library.
- Ask before changing a score definition, the task schema, or what the model is allowed to see.
- Run `pytest` before a remote evaluation.
- A working pilot matters more than a large dataset or a polished dashboard.
