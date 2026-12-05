"""File and command tools. The command log is kept by this process."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

SECRET_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
BANNED_FRAGMENTS = ("/tests", "/solution", "/logs", "/bundle", "/proc")
ALLOWED_PROGRAMS = {"python", "python3", "pytest"}
MAX_OUTPUT = 16_000

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files under the task workspace.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file in the task workspace.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or replace a text file in the task workspace.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Run python or pytest in the workspace. Pass argv as a list of strings.",
            "parameters": {
                "type": "object",
                "properties": {
                    "argv": {"type": "array", "items": {"type": "string"}},
                    "timeout_sec": {"type": "integer"},
                },
                "required": ["argv"],
                "additionalProperties": False,
            },
        },
    },
]


def resolve_under(root: Path, relative: str) -> Path:
    if relative is None or relative == "" or relative == ".":
        return root.resolve()
    candidate = Path(relative)
    if candidate.is_absolute() or any(part == ".." for part in candidate.parts):
        raise ValueError("path escapes the workspace")
    resolved = (root / candidate).resolve()
    workspace = root.resolve()
    if resolved != workspace and workspace not in resolved.parents:
        raise ValueError("path escapes the workspace")
    return resolved


def scrub_environment(source: dict[str, str] | None = None) -> dict[str, str]:
    clean = {}
    for key, value in (source if source is not None else os.environ).items():
        upper = key.upper()
        if any(marker in upper for marker in SECRET_MARKERS):
            continue
        clean[key] = value
    return clean


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.commands: list[dict] = []
        self.tool_log: list[dict] = []

    def dispatch(self, name: str, arguments: dict) -> dict:
        handler = {
            "list_files": self.list_files,
            "read_file": self.read_file,
            "write_file": self.write_file,
            "run_command": self.run_command,
        }.get(name)
        if handler is None:
            result = {"ok": False, "error": f"unknown tool {name}"}
        else:
            try:
                result = handler(**arguments) if arguments else handler()
            except TypeError:
                result = {"ok": False, "error": "invalid arguments"}
            except ValueError as error:
                result = {"ok": False, "error": str(error)}
        self.tool_log.append({"tool": name, "ok": result.get("ok", False)})
        return result

    def list_files(self, path: str = ".") -> dict:
        try:
            folder = resolve_under(self.root, path)
        except ValueError as error:
            return {"ok": False, "error": str(error)}
        if not folder.is_dir():
            return {"ok": False, "error": "not a directory"}
        names = []
        for child in sorted(folder.rglob("*")):
            if any(part in {".git", "__pycache__", ".pytest_cache"} for part in child.relative_to(folder).parts):
                continue
            if child.is_symlink():
                continue
            names.append(child.relative_to(self.root).as_posix())
            if len(names) >= 200:
                break
        return {"ok": True, "files": names}

    def read_file(self, path: str) -> dict:
        try:
            target = resolve_under(self.root, path)
        except ValueError as error:
            return {"ok": False, "error": str(error)}
        if not target.is_file():
            return {"ok": False, "error": "file not found"}
        text = target.read_text(encoding="utf-8", errors="replace")
        truncated = len(text) > 100_000
        return {"ok": True, "path": path, "content": text[:100_000], "truncated": truncated}

    def write_file(self, path: str, content: str) -> dict:
        if not isinstance(content, str) or len(content) > 200_000:
            return {"ok": False, "error": "content is empty or too large"}
        try:
            target = resolve_under(self.root, path)
        except ValueError as error:
            return {"ok": False, "error": str(error)}
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
        return {"ok": True, "path": path, "bytes": len(content.encode("utf-8"))}

    def run_command(self, argv: list[str], timeout_sec: int = 30) -> dict:
        if not isinstance(argv, list) or not argv or len(argv) > 12:
            return self._reject(argv if isinstance(argv, list) else [], "argv must be a short list")
        if not all(isinstance(item, str) and len(item) <= 500 for item in argv):
            return self._reject(argv, "invalid argv")
        program = Path(argv[0]).name
        if program not in ALLOWED_PROGRAMS:
            return self._reject(argv, "only python and pytest are allowed")
        if any(fragment in item for item in argv for fragment in BANNED_FRAGMENTS):
            return self._reject(argv, "command reaches outside the workspace")
        for item in argv:
            if item.startswith("-") or "/" not in item and "\\" not in item:
                continue
            try:
                resolve_under(self.root, item)
            except ValueError:
                return self._reject(argv, "command reaches outside the workspace")
        timeout = 30 if not isinstance(timeout_sec, int) else max(1, min(timeout_sec, 60))
        try:
            completed = subprocess.run(
                argv,
                cwd=self.root,
                env=scrub_environment(),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            entry = {
                "argv": argv,
                "exit_code": None,
                "timed_out": True,
                "rejected": False,
            }
            self.commands.append(entry)
            return {
                "ok": False,
                "timed_out": True,
                "stdout": _clip(error.stdout),
                "stderr": _clip(error.stderr),
            }
        entry = {"argv": argv, "exit_code": completed.returncode, "timed_out": False, "rejected": False}
        self.commands.append(entry)
        return {
            "ok": completed.returncode == 0,
            "exit_code": completed.returncode,
            "stdout": _clip(completed.stdout),
            "stderr": _clip(completed.stderr),
        }

    def _reject(self, argv: list[str], message: str) -> dict:
        self.commands.append({"argv": argv, "exit_code": None, "timed_out": False, "rejected": True})
        return {"ok": False, "error": message}


def _clip(value) -> str:
    text = value if isinstance(value, str) else ""
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    if len(text) <= MAX_OUTPUT:
        return text
    return text[:MAX_OUTPUT] + "\n...[truncated]"
