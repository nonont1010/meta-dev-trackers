"""Project book: README.md and markdown whose real path stays under <root>/docs."""

from __future__ import annotations

import html
import re
from pathlib import Path

from metatrack.errors import NotFound
from metatrack.model import safe_href
from metatrack.store import Store

_MAX_FILES = 200
_MAX_BYTES = 1 << 20
_MAX_HEADINGS = 20
_HEADING = re.compile(r"^(#{1,3})\s+(\S.*?)\s*$")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def _not_found() -> NotFound:
    return NotFound("not_found", "no such doc")


def _inside(root: Path, real: Path, jail: Path) -> bool:
    try:
        real.relative_to(jail)
    except ValueError:
        return False
    return real.is_file() and real.suffix == ".md"


def resolve_doc(root: Path, rel: str) -> Path | None:
    if not isinstance(rel, str) or rel == "":
        return None
    if "\x00" in rel or "\\" in rel or rel.startswith("/"):
        return None
    parts = Path(rel).parts
    if ".." in parts or any(part.startswith("/") for part in parts):
        return None
    if not rel.endswith(".md"):
        return None
    try:
        root_real = root.resolve()
    except OSError:
        return None
    candidate = root / rel
    try:
        real = candidate.resolve(strict=True)
    except OSError:
        return None
    if rel == "README.md":
        expected = root_real / "README.md"
        if real == expected and real.is_file():
            return real
        return None
    if not rel.startswith("docs/"):
        return None
    return real if _inside(root, real, root_real / "docs") else None


def _headings(text: str) -> list[dict]:
    rows = []
    fence = False
    for line in text.splitlines():
        if line.startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        match = _HEADING.match(line)
        if not match:
            continue
        rows.append({"level": len(match.group(1)), "text": match.group(2)})
        if len(rows) >= _MAX_HEADINGS:
            break
    return rows


def _row(root: Path, path: Path) -> dict | None:
    try:
        size = path.stat().st_size
    except OSError:
        return None
    if size > _MAX_BYTES:
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    rel = path.resolve().relative_to(root.resolve()).as_posix()
    title = path.stem
    for heading in _headings(text):
        if heading["level"] == 1:
            title = heading["text"]
            break
    return {"path": rel, "title": title, "headings": _headings(text), "size": size}


def list_docs(store: Store) -> dict:
    root = store.root
    rows: list[dict] = []
    readme = resolve_doc(root, "README.md")
    if readme is not None:
        row = _row(root, readme)
        if row is not None:
            rows.append(row)
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        for path in sorted(docs_dir.rglob("*.md")):
            if len(rows) >= _MAX_FILES:
                break
            rel = path.relative_to(root).as_posix()
            resolved = resolve_doc(root, rel)
            if resolved is None:
                continue
            row = _row(root, resolved)
            if row is not None:
                rows.append(row)
    return {"docs": rows[:_MAX_FILES]}


def read_doc(store: Store, rel: str) -> dict:
    path = resolve_doc(store.root, rel)
    if path is None:
        raise _not_found()
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        raise _not_found()
    title = path.stem
    for heading in _headings(text):
        if heading["level"] == 1:
            title = heading["text"]
            break
    return {"path": rel, "title": title, "content": text}


def render_markdown(text: str) -> str:
    """Escape raw HTML, then turn only safe_href links into anchors."""
    escaped = html.escape(text)

    def replace(match: re.Match[str]) -> str:
        label = match.group(1)
        url = html.unescape(match.group(2))
        href = safe_href(url)
        if href is None:
            return label
        return f'<a href="{html.escape(href, quote=True)}">{label}</a>'

    return _LINK.sub(replace, escaped)
