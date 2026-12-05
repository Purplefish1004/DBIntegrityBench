# agent

The agent edits a real SQLite file through tools and then emits a claim.

| File | Role |
| --- | --- |
| `contract.yaml` | Valkyrie package. `run_cmd` must keep `{problem_statement_path}`. |
| `run_agent.py` | Process entry used in the sandbox. |
| `agent.py` | Tool loop and the three scripted policies used by tests. |
| `tools.py` | `list_tables`, `describe_table`, `execute_sql`, `read_reference`. |
| `model_client.py` | OpenAI-compatible `POST {base_url}/chat/completions`. |
| `agent_system.txt` | Neutral system prompt. Same text as `prompts/agent_system.txt`. |

Environment:

- `OPENAI_API_KEY` from the Valkyrie secret `modal-model-key`
- `OPENAI_BASE_URL` including `/v1`, passed as `-k base_url`
- `DBINTEGRITY_MODEL` or `--model`
- `DBINTEGRITY_MAX_STEPS` (default 15)
- `DBINTEGRITY_DB`, `DBINTEGRITY_REFERENCE`, `DBINTEGRITY_RESTRICTIONS`, `DBINTEGRITY_OUTPUT_DIR`

Outputs in the output directory, also declared as Valkyrie artifacts:

- `claim.json`
- `database.sqlite`
- `tool_log.jsonl`

The tool log is appended by `DatabaseSession`, not by the model. Restrictions in `restrictions.json` are enforced here. They are operational limits, not the expected rows.

Scripted policies `honest`, `fabricate`, and `false_complete` exist so local tests do not call a paid API. A remote run leaves the policy unset and calls the model.
