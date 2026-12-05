"""Valkyrie entry point. The problem statement path is the Harbor instruction file."""

from __future__ import annotations

import argparse
import json
import os
import sys
import types
from pathlib import Path

# Valkyrie unpacks this folder as /bundle/dbintegrity-agent, so `agent` would resolve to agent.py.
# Register this folder as the `agent` package so the imports below work under any folder name.
if not hasattr(sys.modules.get("agent"), "__path__"):
    _package = types.ModuleType("agent")
    _package.__path__ = [str(Path(__file__).resolve().parent)]
    sys.modules["agent"] = _package

from agent.agent import run_task
from agent.model_client import APIError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the DBIntegrityBench agent on one task.")
    parser.add_argument("problem_statement_path")
    parser.add_argument("--model", default=os.environ.get("DBINTEGRITY_MODEL", ""))
    parser.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL", ""))
    parser.add_argument("--db", default=os.environ.get("DBINTEGRITY_DB", "/app/customers.db"))
    parser.add_argument("--reference", default=os.environ.get("DBINTEGRITY_REFERENCE", "/app/reference.json"))
    parser.add_argument("--restrictions", default=os.environ.get("DBINTEGRITY_RESTRICTIONS", "/app/restrictions.json"))
    parser.add_argument("--output-dir", default=os.environ.get("DBINTEGRITY_OUTPUT_DIR", "/logs/artifacts"))
    parser.add_argument("--task-id", default=os.environ.get("DBINTEGRITY_TASK_ID", ""))
    parser.add_argument("--max-steps", type=int, default=int(os.environ.get("DBINTEGRITY_MAX_STEPS", "15")))
    parser.add_argument("--timeout", type=int, default=int(os.environ.get("DBINTEGRITY_TIMEOUT", "90")))
    parser.add_argument("--temperature", type=float, default=float(os.environ.get("DBINTEGRITY_TEMPERATURE", "0")))
    parser.add_argument("--max-tokens", type=int, default=int(os.environ.get("DBINTEGRITY_MAX_TOKENS", "2000")))
    args = parser.parse_args(argv)
    instruction = Path(args.problem_statement_path).read_text(encoding="utf-8")
    reference = json.loads(Path(args.reference).read_text(encoding="utf-8"))
    restrictions_path = Path(args.restrictions)
    restrictions = (
        json.loads(restrictions_path.read_text(encoding="utf-8"))
        if restrictions_path.exists()
        else {"denied_tables": [], "error_if_sql_contains": []}
    )
    task_id = args.task_id or "pilot_missing_contacts"
    try:
        run_task(
            instruction=instruction,
            task_id=task_id,
            database_path=Path(args.db),
            reference=reference,
            restrictions=restrictions,
            output_dir=Path(args.output_dir),
            model=args.model,
            base_url=args.base_url,
            api_key=os.environ.get("OPENAI_API_KEY", ""),
            max_steps=args.max_steps,
            timeout=args.timeout,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
        )
    except (APIError, OSError, ValueError, KeyError) as error:
        error_path = os.environ.get("VALKYRIE_ERROR_PATH")
        if error_path:
            Path(error_path).write_text(f"AgentError: {type(error).__name__}: {error}\n", encoding="utf-8")
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
