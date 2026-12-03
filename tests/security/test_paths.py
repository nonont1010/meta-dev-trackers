import os

from metatrack.store import resolve_artifact


def _make_allowed_file(root, rel="out/shots/pic.png", content=b"img"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


# --- TC-N03: plan.json and traversal are never resolvable -----------------


def test_resolve_artifact_rejects_tracker_plan(tmp_path):
    plan_dir = tmp_path / ".tracker"
    plan_dir.mkdir()
    (plan_dir / "plan.json").write_text("{}", encoding="utf-8")
    assert resolve_artifact(tmp_path, ".tracker/plan.json") is None


def test_resolve_artifact_rejects_parent_traversal(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    plan_dir = tmp_path / ".tracker"
    plan_dir.mkdir()
    (plan_dir / "plan.json").write_text("{}", encoding="utf-8")
    assert resolve_artifact(root, "../.tracker/plan.json") is None


def test_resolve_artifact_rejects_absolute_path(tmp_path):
    _make_allowed_file(tmp_path)
    assert resolve_artifact(tmp_path, "/etc/passwd") is None


def test_resolve_artifact_rejects_backslash(tmp_path):
    _make_allowed_file(tmp_path)
    assert resolve_artifact(tmp_path, "out\\shots\\pic.png") is None


def test_resolve_artifact_rejects_nul(tmp_path):
    _make_allowed_file(tmp_path)
    assert resolve_artifact(tmp_path, "out/shots/pic.png\x00") is None


def test_resolve_artifact_rejects_notes_txt(tmp_path):
    notes = tmp_path / "out" / "notes.txt"
    notes.parent.mkdir(parents=True)
    notes.write_text("secret notes", encoding="utf-8")
    assert resolve_artifact(tmp_path, "out/notes.txt") is None


def test_resolve_artifact_rejects_directory(tmp_path):
    (tmp_path / "out" / "shots").mkdir(parents=True)
    assert resolve_artifact(tmp_path, "out/shots") is None


def test_resolve_artifact_accepts_allowed_dirs(tmp_path):
    _make_allowed_file(tmp_path, "out/shots/pic.png")
    _make_allowed_file(tmp_path, "out/previews/pic2.png")
    _make_allowed_file(tmp_path, "dist/bundle.js")
    assert resolve_artifact(tmp_path, "out/shots/pic.png") == (tmp_path / "out/shots/pic.png").resolve()
    assert resolve_artifact(tmp_path, "out/previews/pic2.png") is not None
    assert resolve_artifact(tmp_path, "dist/bundle.js") is not None


def test_resolve_artifact_missing_file_is_none(tmp_path):
    (tmp_path / "out" / "shots").mkdir(parents=True)
    assert resolve_artifact(tmp_path, "out/shots/missing.png") is None


# --- TC-N04: symlink escaping the allowed dirs returns None ---------------


def test_resolve_artifact_symlink_escape_returns_none(tmp_path):
    root = tmp_path / "root"
    shots = root / "out" / "shots"
    shots.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.png"
    secret.write_bytes(b"secret")

    link = shots / "escape.png"
    try:
        os.symlink(secret, link)
    except (OSError, NotImplementedError):
        return  # symlinks unsupported here; nothing more to assert

    assert resolve_artifact(root, "out/shots/escape.png") is None


def test_resolve_artifact_symlink_inside_allowed_dirs_is_ok(tmp_path):
    root = tmp_path / "root"
    shots = root / "out" / "shots"
    shots.mkdir(parents=True)
    real = shots / "real.png"
    real.write_bytes(b"img")

    link = shots / "alias.png"
    try:
        os.symlink(real, link)
    except (OSError, NotImplementedError):
        return

    assert resolve_artifact(root, "out/shots/alias.png") is not None
