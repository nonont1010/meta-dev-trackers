"""TC-FB01..05. Sidekick log, ack lines, and the newest-50 cap."""

from datetime import datetime, timezone

import pytest

from metatrack import commands
from metatrack.errors import NotFound, ValidationError
from metatrack.store import Store

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)


def test_tc_fb01_add_is_open_and_changes_the_hash(tmp_path):
    store = Store(tmp_path)
    before = commands.snapshot(store, now=NOW)["hash"]
    commands.add_feedback(store, "routes landed", surface="cli", now=NOW)
    after = commands.snapshot(store, now=NOW)
    assert after["hash"] != before
    assert after["feedback"][0]["status"] == "open"
    assert after["feedback"][0]["text"] == "routes landed"


def test_tc_fb02_empty_and_overlong_text_write_nothing(tmp_path):
    store = Store(tmp_path)
    commands.add_feedback(store, "kept", surface="cli", now=NOW)
    path = tmp_path / ".tracker" / "feedback.jsonl"
    before = path.read_bytes()
    for text in ("", "x" * 2001):
        with pytest.raises(ValidationError) as caught:
            commands.add_feedback(store, text, surface="cli", now=NOW)
        assert caught.value.code == "bad_text"
    assert path.read_bytes() == before


def test_tc_fb03_ack_appends_a_second_line(tmp_path):
    store = Store(tmp_path)
    opened = commands.add_feedback(store, "look here", surface="cli", now=NOW)
    commands.ack_feedback(store, opened["feedback"]["id"], now=NOW)
    raw = (tmp_path / ".tracker" / "feedback.jsonl").read_text(encoding="utf-8")
    assert raw.count("\n") == 2
    listed = commands.list_feedback(store)["feedback"]
    assert listed[0]["status"] == "ack"


def test_tc_fb04_bad_line_is_skipped_and_the_file_is_not_rewritten(tmp_path):
    store = Store(tmp_path)
    commands.add_feedback(store, "one", surface="cli", now=NOW)
    commands.add_feedback(store, "two", surface="cli", now=NOW)
    path = tmp_path / ".tracker" / "feedback.jsonl"
    lines = path.read_bytes().splitlines()
    path.write_bytes(lines[0] + b"\nnot-json\n" + lines[1] + b"\n")
    before = path.read_bytes()
    listed = commands.list_feedback(store)["feedback"]
    assert path.read_bytes() == before
    assert {row["text"] for row in listed} == {"one", "two"}


def test_tc_fb05_list_is_the_newest_50(tmp_path):
    store = Store(tmp_path)
    for index in range(60):
        commands.add_feedback(store, f"c{index:02d}", surface="cli", now=NOW)
    texts = [row["text"] for row in commands.list_feedback(store)["feedback"]]
    assert len(texts) == 50
    assert "c59" in texts
    assert "c00" not in texts


def test_ack_unknown_id(tmp_path):
    store = Store(tmp_path)
    with pytest.raises(NotFound) as caught:
        commands.ack_feedback(store, "missing", now=NOW)
    assert caught.value.code == "unknown_feedback"
