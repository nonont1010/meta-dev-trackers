"""Security tests for the GET /files/<rel> route and the static page.

TC-N05: traversal and out/notes.txt never surface plan or notes contents,
and the route answers 404 (never 403) so existence outside the jail is not
confirmed. The HTML half of TC-N11 checks the safeHref function ships
verbatim in the static page.
"""

from __future__ import annotations

import http.client
from datetime import datetime, timezone

from metatrack import commands, web
from metatrack.store import Store
from metatrack.web import INDEX_PATH

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)

_SAFE_HREF_JS = """function safeHref(url) {
  if (typeof url !== "string") return "";
  if (url.startsWith("https://") || url.startsWith("http://") || (url.startsWith("/") && !url.startsWith("//"))) return url;
  return "";
}"""


def _start(tmp_path):
    store = Store(tmp_path)
    port = web.serve(store, "127.0.0.1", 0)
    return store, port


def _get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


# --- TC-N05 ----------------------------------------------------------


def test_files_route_rejects_plan_traversal(tmp_path):
    store, port = _start(tmp_path)
    commands.init_project(store, "SecretProjectName", force=False, now=NOW)

    status, body = _get(port, "/files/../.tracker/plan.json")
    assert status == 404
    assert status != 403
    assert b"SecretProjectName" not in body


def test_files_route_rejects_out_notes_txt(tmp_path):
    store, port = _start(tmp_path)
    notes = tmp_path / "out" / "notes.txt"
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text("super secret build notes", encoding="utf-8")

    status, body = _get(port, "/files/out/notes.txt")
    assert status == 404
    assert status != 403
    assert b"super secret build notes" not in body
    assert body != b"super secret build notes"


# --- TC-N11 (HTML half): the page ships safeHref verbatim -----------------


def test_index_html_contains_verbatim_safe_href_and_project_id():
    html = INDEX_PATH.read_text(encoding="utf-8")
    assert _SAFE_HREF_JS in html
    assert 'id="project"' in html
