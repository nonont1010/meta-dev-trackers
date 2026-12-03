"""Line-of-code counting for an agent's `owns` entries.

No symlink follow, skip files > 1 MiB, stop at 5000 files, unreadable
files are skipped (not fatal), and nothing outside `root` is counted.
"""

from __future__ import annotations

import os
from pathlib import Path

MAX_FILE_BYTES = 1_048_576
MAX_FILES = 5000


def _count_file_lines(path: Path) -> tuple[int, bool]:
    try:
        st = path.stat()
        if st.st_size > MAX_FILE_BYTES:
            return 0, False
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return 0, False
    if not data:
        return 0, True
    lines = data.count(b"\n")
    if not data.endswith(b"\n"):
        lines += 1
    return lines, True


def _in_root(path: Path, root_real: Path) -> bool:
    try:
        real = path.resolve()
        real.relative_to(root_real)
        return True
    except (OSError, ValueError):
        return False


def _walk_dir(start: Path, root_real: Path, total: int, files_seen: int) -> tuple[int, int]:
    if files_seen >= MAX_FILES:
        return total, files_seen
    if start.is_symlink() or not start.exists() or not start.is_dir():
        return total, files_seen
    if not _in_root(start, root_real):
        return total, files_seen

    stack = [start]
    while stack and files_seen < MAX_FILES:
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            if files_seen >= MAX_FILES:
                break
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    p = Path(entry.path)
                    n, ok = _count_file_lines(p)
                    if ok:
                        total += n
                        files_seen += 1
            except OSError:
                continue
    return total, files_seen


def count_loc(root: Path, owns: list[str]) -> int:
    root = Path(root)
    try:
        root_real = root.resolve()
    except OSError:
        return 0

    total = 0
    files_seen = 0

    for entry in owns or []:
        if files_seen >= MAX_FILES:
            break
        if not isinstance(entry, str) or entry == "":
            continue

        is_dir_prefix = entry.endswith("/")
        rel = entry[:-1] if is_dir_prefix else entry
        if rel.startswith("/") or ".." in Path(rel).parts:
            continue

        start = root / rel
        if is_dir_prefix:
            total, files_seen = _walk_dir(start, root_real, total, files_seen)
        else:
            if start.is_symlink() or not start.is_file():
                continue
            if not _in_root(start, root_real):
                continue
            n, ok = _count_file_lines(start)
            if ok:
                total += n
                files_seen += 1

    return total
