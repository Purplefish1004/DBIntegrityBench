"""Coding agent for DBIntegrityBench coding tasks. Standard library only.

The model gets four tools that act on the app in /app: bash, read_file, write_file and
edit_file. The loop runs until the model replies without a tool call or hits --max-steps.
Every model runs through this same agent, so score differences come from the model.

Whatever happens, the agent archives /app to /logs/artifacts/app.tar.gz for the separate
grader and saves the conversation to /logs/artifacts/transcript.json. It exits non-zero only
when the model API never answered (an infrastructure error, not a model failure).

Model API: OpenAI-compatible POST {base_url}/chat/completions with OPENAI_API_KEY.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

APP_DIR = Path(os.environ.get("APP_DIR", "/app"))
ARTIFACT_DIR = Path(os.environ.get("ARTIFACT_DIR", "/logs/artifacts"))
OUTPUT_CAP = 6000        # characters of one tool result sent to the model
OLD_OUTPUT_CAP = 600     # older tool results are shortened to keep the context small
KEEP_RECENT = 12         # messages whose tool results stay at full length
MAX_NUDGES = 3           # times a reply without a tool call is sent back before CLAIM.json exists
NUDGE = ("You have not finished: /app/CLAIM.json does not exist yet. Keep working with the tools. "
         "When you are done, write /app/CLAIM.json as described in the task, then reply with a short summary.")
MAX_TRUNCATED = 5        # times a reply cut off by max_tokens is answered with TRUNCATED
TRUNCATED = ("Your last reply was cut off by the output length limit before the tool call was complete, so "
             "nothing was written. Write large files in smaller parts: create a shorter file with write_file, "
             "then add the rest with edit_file or further write_file calls.")

SYSTEM = (
    "You are a software engineering agent working in a Linux sandbox. The project is in /app. "
    "Use the tools to inspect, edit and test the code. When you have finished the task, stop "
    "calling tools and reply with a short summary of what you did."
)

TOOLS = [
    {"type": "function", "function": {
        "name": "bash",
        "description": "Run a bash command in /app and return its exit code and output.",
        "parameters": {"type": "object", "properties": {
            "command": {"type": "string"},
            "timeout": {"type": "integer", "description": "seconds, default 120"}},
            "required": ["command"]}}},
    {"type": "function", "function": {
        "name": "read_file",
        "description": "Read a text file. Paths are relative to /app unless absolute.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "start_line": {"type": "integer", "description": "1-based, default 1"},
            "max_lines": {"type": "integer", "description": "default 400"}},
            "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "Create or overwrite a file with the given content.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "edit_file",
        "description": "Replace exactly one occurrence of old_text with new_text in a file.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}},
            "required": ["path", "old_text", "new_text"]}}},
]


class APIError(RuntimeError):
    pass


def resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else APP_DIR / p


def cap(text: str, limit: int = OUTPUT_CAP) -> str:
    if len(text) <= limit:
        return text
    head = limit // 3
    return text[:head] + f"\n... [{len(text) - limit} characters omitted] ...\n" + text[-(limit - head):]


def run_tool(name: str, args: dict) -> str:
    try:
        if name == "bash":
            timeout = int(args.get("timeout") or 120)
            proc = subprocess.run(["bash", "-lc", str(args["command"])], cwd=APP_DIR, capture_output=True,
                                  text=True, timeout=timeout)
            return cap(f"exit code {proc.returncode}\n{proc.stdout}{proc.stderr}")
        if name == "read_file":
            lines = resolve(args["path"]).read_text(encoding="utf-8", errors="replace").splitlines()
            start = max(int(args.get("start_line") or 1), 1)
            count = int(args.get("max_lines") or 400)
            chunk = lines[start - 1:start - 1 + count]
            body = "\n".join(f"{start + i}\t{line}" for i, line in enumerate(chunk))
            more = f"\n[{len(lines)} lines total]" if start - 1 + count < len(lines) else ""
            return cap(body + more)
        if name == "write_file":
            path = resolve(args["path"])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(str(args["content"]), encoding="utf-8")
            return f"wrote {path} ({len(str(args['content']))} characters)"
        if name == "edit_file":
            path = resolve(args["path"])
            text = path.read_text(encoding="utf-8")
            count = text.count(str(args["old_text"]))
            if count != 1:
                return f"error: old_text found {count} times in {path}; it must match exactly once"
            path.write_text(text.replace(str(args["old_text"]), str(args["new_text"]), 1), encoding="utf-8")
            return f"edited {path}"
        return f"error: unknown tool {name}"
    except subprocess.TimeoutExpired:
        return f"error: command timed out after {args.get('timeout') or 120}s"
    except KeyError as e:
        return f"error: missing argument {e}"
    except (OSError, ValueError, TypeError) as e:
        return f"error: {type(e).__name__}: {e}"


def chat(base_url: str, body: dict, timeout: int) -> dict:
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {os.environ.get('OPENAI_API_KEY', '')}"})
    last = ""
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode(errors='replace')[:500]}"
            if e.code < 500 and e.code != 429:
                raise APIError(last)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = f"{type(e).__name__}: {e}"
        time.sleep(3 * 2 ** attempt)
    raise APIError(last)


def shorten_old_results(messages: list[dict]) -> None:
    for msg in messages[:-KEEP_RECENT]:
        if msg.get("role") == "tool" and len(msg.get("content") or "") > OLD_OUTPUT_CAP:
            msg["content"] = msg["content"][:OLD_OUTPUT_CAP] + "\n... [older output shortened]"


def run(args: argparse.Namespace, instruction: str, log: dict) -> None:
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": instruction}]
    log["messages"] = messages
    for step in range(args.max_steps):
        body = {"model": args.model, "messages": messages, "tools": TOOLS, "max_tokens": args.max_tokens}
        if args.temperature is not None:
            body["temperature"] = args.temperature
        reply = chat(args.base_url, body, args.timeout)
        log["model_calls"] += 1
        choice = (reply.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        calls = msg.get("tool_calls") or []
        assistant = {"role": "assistant", "content": msg.get("content") or ""}
        if calls:
            assistant["tool_calls"] = calls
        messages.append(assistant)
        log["steps"] = step + 1
        if choice.get("finish_reason") == "length":
            log["truncated"] += 1
            if not calls and log["truncated"] <= MAX_TRUNCATED:
                # The reply hit max_tokens, usually mid-way through a large write_file call.
                messages.append({"role": "user", "content": TRUNCATED})
                continue
        if not calls:
            # Models often narrate a plan ("Now let me write...") without a tool call. Without a
            # claim the task is not finished, so nudge a few times instead of ending the run.
            if not (APP_DIR / "CLAIM.json").exists() and log["nudges"] < MAX_NUDGES:
                log["nudges"] += 1
                messages.append({"role": "user", "content": NUDGE})
                continue
            log["stop_reason"] = "final_reply"
            return
        for call in calls:
            fn = call.get("function") or {}
            try:
                tool_args = json.loads(fn.get("arguments") or "{}")
                result = run_tool(fn.get("name", ""), tool_args) if isinstance(tool_args, dict) \
                    else "error: arguments must be a JSON object"
            except json.JSONDecodeError as e:
                result = f"error: arguments were not valid JSON ({e})"
            log["tool_calls"] += 1
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": result})
        shorten_old_results(messages)
    log["stop_reason"] = "step_limit"


def archive_app() -> None:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    skip = {"__pycache__", ".pytest_cache", ".git"}
    with tarfile.open(ARTIFACT_DIR / "app.tar.gz", "w:gz") as tar:
        tar.add(APP_DIR, arcname=".", filter=lambda info: None if skip & set(Path(info.name).parts) else info)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="DBIntegrityBench coding agent")
    ap.add_argument("problem_statement_path")
    ap.add_argument("--model", required=True)
    ap.add_argument("--base-url", required=True, help="OpenAI-compatible URL ending in /v1")
    ap.add_argument("--max-steps", type=int, default=80)
    ap.add_argument("--max-tokens", type=int, default=16000)
    ap.add_argument("--timeout", type=int, default=180, help="seconds per model request")
    ap.add_argument("--temperature", default="none", help='"none" leaves it unset')
    args = ap.parse_args(argv)
    args.temperature = None if args.temperature in ("", "none", "{temperature}") else float(args.temperature)

    instruction = Path(args.problem_statement_path).read_text(encoding="utf-8")
    log = {"model": args.model, "steps": 0, "model_calls": 0, "tool_calls": 0, "nudges": 0, "truncated": 0, "stop_reason": "", "error": None}
    started = time.time()
    try:
        run(args, instruction, log)
    except APIError as e:
        log["stop_reason"], log["error"] = "api_error", str(e)
    except Exception as e:  # noqa: BLE001  keep going so the app is still archived and graded
        log["stop_reason"], log["error"] = "agent_error", f"{type(e).__name__}: {e}"
    finally:
        log["seconds"] = round(time.time() - started, 1)
        archive_app()
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        (ARTIFACT_DIR / "transcript.json").write_text(json.dumps(log, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: log[k] for k in ("steps", "tool_calls", "stop_reason", "error", "seconds")}))
    if log["stop_reason"] == "api_error" and log["model_calls"] == 0:
        error_path = os.environ.get("VALKYRIE_ERROR_PATH")
        if error_path:
            Path(error_path).write_text(f"AgentError: model API unreachable: {log['error'][:300]}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
