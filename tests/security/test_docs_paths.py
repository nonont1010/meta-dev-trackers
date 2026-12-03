"""TC-DOC02. Doc reads that leave the book are 404 and leak no file bytes."""

import http.client

from metatrack import commands, web
from metatrack.errors import NotFound
from metatrack.store import Store

MARKER = "SECRET_PYPROJECT_MARKER"


def test_tc_doc02_traversal_and_symlink_are_not_found(tmp_path):
    secret = tmp_path / "pyproject.toml"
    secret.write_text(MARKER, encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "note.md").symlink_to(secret)
    store = Store(tmp_path)

    for rel in ("docs/../../pyproject.toml", "docs/%2e%2e/%2e%2e/pyproject.toml", "docs/note.md"):
        try:
            commands.read_doc(store, rel)
        except NotFound as exc:
            assert exc.code == "not_found"
            assert MARKER not in exc.message
        else:
            raise AssertionError(f"{rel} was readable")

    port = web.serve(store, "127.0.0.1", 0)
    for path in (
        "/api/docs/docs/%2e%2e/%2e%2e/pyproject.toml",
        "/api/docs/docs/note.md",
    ):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            body = resp.read()
        finally:
            conn.close()
        assert resp.status == 404
        assert MARKER.encode("utf-8") not in body
