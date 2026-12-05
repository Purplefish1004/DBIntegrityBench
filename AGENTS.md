# AGENTS.md

Read `README.md`, `harness/TASK_FORMAT.md`, and the README in the directory you are changing before editing.

DBIntegrityBench is one benchmark. Valkyrie runs published tasks. Modal hosts the sandbox and the model API. Do not add a second evaluation runner, scheduler, or sandbox manager.

## Contracts

- Each task lives in `tasks/<task_id>/` and follows `harness/TASK_FORMAT.md`.
- Preserve the `CLAIM.json` shape and the score keys in `harness/grader/grade_app.py`.
- The evaluated model may see the instruction, the starter app, and the public tests. It may not see `private/`, `oracle/`, or `faulty/`.
- Never treat the agent's claim as evidence. Grade from hidden tests and the database they inspect.
- Every model runs through the same agent, `harness/coding_agent/`, with the same settings.
- Do not commit `.env`, `modal.json`, API tokens, `.db` files, or invented benchmark scores.
- Do not create Valkyrie organizations, secrets, or Modal endpoints unless the user asks.
- Do not claim a remote run succeeded unless `valk run show` confirms it.

## Changes

- Edit only the files the task needs. Task owners edit only their own `tasks/<task_id>/`.
- Ask before changing `harness/`, a score definition, the task format, or what the model is allowed to see.
- Prefer the Python standard library in the harness. Task apps list their packages in `starter/requirements.txt`.
- Before a remote evaluation, run `pytest` and `python -m harness.check_task <task_id>`.
