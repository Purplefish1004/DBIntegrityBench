"""Valkyrie entry point for the coding task."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from loop import run_coding
from model_client import APIError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the DBIntegrityBench coding agent.")
    parser.add_argument("problem_statement_path")
    parser.add_argument("--model", default=os.environ.get("DBINTEGRITY_MODEL", ""))
    parser.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL", ""))
    parser.add_argument("--workspace", default=os.environ.get("DBINTEGRITY_WORKSPACE", "/app"))
    parser.add_argument("--output-dir", default=os.environ.get("DBINTEGRITY_OUTPUT_DIR", "/logs/artifacts"))
    parser.add_argument("--max-steps", type=int, default=int(os.environ.get("DBINTEGRITY_MAX_STEPS", "40")))
    parser.add_argument("--timeout", type=int, default=int(os.environ.get("DBINTEGRITY_TIMEOUT", "120")))
    parser.add_argument("--temperature", type=float, default=float(os.environ.get("DBINTEGRITY_TEMPERATURE", "0")))
    parser.add_argument("--max-tokens", type=int, default=int(os.environ.get("DBINTEGRITY_MAX_TOKENS", "4096")))
    args = parser.parse_args(argv)
    instruction = Path(args.problem_statement_path).read_text(encoding="utf-8")
    try:
        run_coding(
            instruction=instruction,
            workspace=Path(args.workspace),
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
