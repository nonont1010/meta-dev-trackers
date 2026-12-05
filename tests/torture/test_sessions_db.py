"""TC-TX14. A broken or locked Antigravity DB is reported, not hidden."""

import sqlite3
import sys
from pathlib import Path

from metatrack import transcripts
from metatrack.transcripts import Homes

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from test_sessions import make_agy_db  # noqa: E402


def test_tc_tx14_db_is_a_directory(tmp_path):
    (tmp_path / "agy" / "conversation_summaries.db").mkdir(parents=True)
    got = transcripts.list_sessions(homes=Homes(tmp_path / "agy", ()), root=tmp_path)
    assert got == {"sessions": [], "errors": [{"harness": "antigravity", "code": "db_unreadable"}]}


def test_tc_tx14_db_is_garbage(tmp_path):
    db = tmp_path / "agy" / "conversation_summaries.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"not a database at all" * 100)
    got = transcripts.list_sessions(homes=Homes(tmp_path / "agy", ()), root=tmp_path)
    assert got["errors"] == [{"harness": "antigravity", "code": "db_unreadable"}]


def test_tc_tx14_db_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(transcripts, "DB_TIMEOUT", 0.1)
    db = tmp_path / "agy" / "conversation_summaries.db"
    make_agy_db(db, [("a", "t", "", "2026-12-04 10:00:00", "", "", "")])
    holder = sqlite3.connect(db)
    holder.execute("PRAGMA locking_mode=EXCLUSIVE")
    holder.execute("BEGIN EXCLUSIVE")
    try:
        got = transcripts.list_sessions(homes=Homes(tmp_path / "agy", ()), root=tmp_path)
    finally:
        holder.rollback()
        holder.close()
    assert got == {"sessions": [], "errors": [{"harness": "antigravity", "code": "db_locked"}]}


def test_claude_projects_unreadable(tmp_path):
    home = tmp_path / "claude"
    home.mkdir()
    (home / "projects").write_text("a file, not a directory")
    got = transcripts.list_sessions(homes=Homes(tmp_path / "agy", (home,)), root=tmp_path)
    assert got == {"sessions": [], "errors": [{"harness": "claude", "code": "dir_unreadable"}]}
