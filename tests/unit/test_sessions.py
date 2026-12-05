"""TC-TX13, TC-TX17. Session discovery and linking (Wave E step 3)."""

import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from metatrack import commands, transcripts
from metatrack.errors import NotFound, ValidationError
from metatrack.store import Store
from metatrack.transcripts import Homes

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
FIX = Path(__file__).resolve().parents[1] / "fixtures" / "transcripts"


def make_agy_db(path: Path, rows: list[tuple]) -> None:
    """rows: (id, title, preview, modified, workspace_uris, status, parent)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE conversation_summaries (conversation_id TEXT, title TEXT, preview TEXT,
        step_count INTEGER, last_modified_time datetime, workspace_uris TEXT, status TEXT,
        agent_name TEXT, parent_conversation_id TEXT, nesting_depth INTEGER)""")
    con.execute("CREATE TABLE conversation_parents (conversation_id TEXT, parent_id TEXT)")
    for cid, title, preview, mod, ws, status, parent in rows:
        con.execute("INSERT INTO conversation_summaries VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (cid, title, preview, 3, mod, ws, status, "", parent, 0))
    con.commit()
    con.close()


def make_claude(home: Path, slug: str, session: str, cwd: str, mtime: float) -> Path:
    d = home / "projects" / slug
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{session}.jsonl"
    lines = [
        {"type": "permission-mode", "sessionId": session},
        {"type": "user", "cwd": cwd, "sessionId": session, "timestamp": "2026-12-03T10:00:00.000Z",
         "message": {"role": "user", "content": "SECRET-CANARY first prompt"}},
    ]
    p.write_text("".join(json.dumps(x) + "\n" for x in lines))
    os.utime(p, (mtime, mtime))
    return p


@pytest.fixture
def world(tmp_path):
    root = tmp_path / "proj"
    (root / "sub").mkdir(parents=True)
    homes = Homes(agy=tmp_path / "agy", claude=(tmp_path / "claude", tmp_path / "claude-pro"))
    make_agy_db(homes.agy / "conversation_summaries.db", [
        ("a-here", "Fix the parser", "SECRET-CANARY preview",
         "2026-12-04 10:00:00.123456789+00:00", json.dumps([f"file://{root}"]),
         "CASCADE_RUN_STATUS_RUNNING", ""),
        ("a-other", "Other work", "", "2026-12-03 09:00:00+00:00", "file:///elsewhere",
         "CASCADE_RUN_STATUS_IDLE", "a-here"),
        ("a-sub", "Sub dir", "", "2026-12-02 09:00:00", f"file://{root}/sub", "", ""),
        ("../bad", "bad id", "", "2026-12-04 11:00:00", "", "", ""),
    ])
    base = datetime(2026, 12, 4, tzinfo=timezone.utc).timestamp()
    slug = str(root).replace("/", "-").replace(".", "-").replace("_", "-")
    make_claude(homes.claude[0], slug, "c-here", str(root), base + 7200)
    make_claude(homes.claude[1], "-elsewhere", "c-other", "/elsewhere", base + 3600)
    return root, homes


def test_tc_tx13_here_keeps_this_project(world):
    root, homes = world
    got = transcripts.list_sessions(homes=homes, root=root, here=True)
    assert got["errors"] == []
    ids = [(s["harness"], s["session"]) for s in got["sessions"]]
    assert ids == [("antigravity", "a-here"), ("claude", "c-here"), ("antigravity", "a-sub")]


def test_all_sessions_sorted_newest_first(world):
    root, homes = world
    got = transcripts.list_sessions(homes=homes, root=root)
    assert [s["session"] for s in got["sessions"]] == ["a-here", "c-here", "c-other", "a-other", "a-sub"]
    a = {s["session"]: s for s in got["sessions"]}
    assert a["a-here"] == {"harness": "antigravity", "session": "a-here", "title": "Fix the parser",
                           "updatedAt": "2026-12-04T10:00:00.123Z", "active": True, "parent": "",
                           "workspace": str(root)}
    assert a["a-other"]["parent"] == "a-here" and a["a-other"]["active"] is False
    assert a["c-here"]["title"] == "" and a["c-here"]["active"] is None
    assert a["c-here"]["workspace"] == str(root)
    assert a["c-here"]["updatedAt"] == "2026-12-04T02:00:00.000Z"


def test_limit(world):
    root, homes = world
    assert len(transcripts.list_sessions(homes=homes, root=root, limit=2)["sessions"]) == 2


def test_no_text_from_sessions(world):
    root, homes = world
    assert "SECRET-CANARY" not in json.dumps(transcripts.list_sessions(homes=homes, root=root))


def test_missing_homes_are_empty(tmp_path):
    got = transcripts.list_sessions(homes=Homes(tmp_path / "x", (tmp_path / "y",)), root=tmp_path)
    assert got == {"sessions": [], "errors": []}


def _store(tmp_path, agents):
    store = Store(tmp_path / "root")
    (tmp_path / "root").mkdir(exist_ok=True)
    commands.init_project(store, "P", force=True, now=NOW)
    plan = store.load_plan()
    plan["agents"] = agents
    store.save_plan(plan)
    return store


def test_tc_tx17_link_then_scrape(tmp_path):
    store = _store(tmp_path, [{"id": "api", "transcript": "old.jsonl", "conversationId": "zz", "role": "be"}])
    homes = Homes(agy=tmp_path / "agy", claude=(tmp_path / "claude",))
    proj = homes.claude[0] / "projects" / "-w"
    proj.mkdir(parents=True)
    shutil.copy(FIX / "claude" / "basic.jsonl", proj / "s1.jsonl")

    res = commands.link_session(store, "api", "claude", "s1", now=NOW)
    assert res["agent"]["harness"] == "claude" and "snapshotHash" in res
    agent = store.load_plan()["agents"][0]
    assert agent == {"id": "api", "role": "be", "harness": "claude", "session": "s1"}
    assert commands.scrape(store, homes=homes, now=NOW)["written"] == ["api"]


def test_link_errors(tmp_path):
    store = _store(tmp_path, [{"id": "api"}])
    with pytest.raises(NotFound) as e:
        commands.link_session(store, "nope", "claude", "s1", now=NOW)
    assert e.value.code == "unknown_agent"
    with pytest.raises(ValidationError) as e:
        commands.link_session(store, "api", "codex", "s1", now=NOW)
    assert e.value.code == "bad_harness"
    with pytest.raises(ValidationError) as e:
        commands.link_session(store, "api", "claude", "../x", now=NOW)
    assert e.value.code == "bad_session"
    assert store.load_plan()["agents"] == [{"id": "api"}]
    with pytest.raises(NotFound) as e:
        commands.link_session(Store(tmp_path / "empty"), "api", "claude", "s1", now=NOW)
    assert e.value.code == "no_plan"
