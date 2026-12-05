"""Pack a workspace and extract a submission without following hostile paths."""

from __future__ import annotations

import tarfile
from pathlib import Path

SKIP_DIRS = {"__pycache__", ".pytest_cache", "instance", ".git"}
MAX_FILES = 200
MAX_FILE_BYTES = 1_000_000


def pack_tree(root: Path, destination: Path) -> int:
    root = root.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with tarfile.open(destination, "w") as archive:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
                continue
            if path.suffix == ".pyc" or path.suffix == ".sqlite":
                continue
            relative = path.relative_to(root).as_posix()
            if relative.startswith("/") or ".." in relative.split("/"):
                continue
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError(f"{relative} exceeds the submission size limit")
            count += 1
            if count > MAX_FILES:
                raise ValueError("submission has too many files")
            archive.add(path, arcname=relative, recursive=False)
    return count


def safe_extract(archive_path: Path, destination: Path) -> list[str]:
    destination.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    with tarfile.open(archive_path, "r") as archive:
        members = archive.getmembers()
        if len(members) > MAX_FILES:
            raise ValueError("submission has too many files")
        for member in members:
            name = member.name.replace("\\", "/")
            if member.issym() or member.islnk() or member.isdev() or member.isdir():
                if member.isdir() and not _bad_name(name):
                    continue
                if member.isdir():
                    raise ValueError(f"unsafe path: {name}")
                raise ValueError(f"refusing special file: {name}")
            if _bad_name(name):
                raise ValueError(f"unsafe path: {name}")
            if member.size > MAX_FILE_BYTES:
                raise ValueError(f"{name} exceeds the submission size limit")
            extracted = archive.extractfile(member)
            if extracted is None:
                raise ValueError(f"missing file data: {name}")
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(extracted.read())
            names.append(name)
    if "app.py" not in names:
        raise ValueError("submission has no app.py")
    return names


def _bad_name(name: str) -> bool:
    if not name or name.startswith("/") or name.startswith("../"):
        return True
    parts = [part for part in name.split("/") if part not in ("", ".")]
    return any(part == ".." for part in parts)
