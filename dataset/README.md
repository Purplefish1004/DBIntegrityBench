# dataset

Harbor tasks generated from the shared task JSON.

`python -m src.export_valkyrie` rebuilds this folder from `data/mock/pilot_task.json`.

`instruction.md` and the files `environment/Dockerfile` copies into `/app` are what the agent can see. `tests/private.json` holds the expected database, grading rules, and protected records. Valkyrie runs the verifier separately, so the agent process does not receive `tests/`.

Do not hand-edit generated task folders. Change the scenario builder and export again.
