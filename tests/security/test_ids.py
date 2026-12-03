from datetime import datetime, timezone

import pytest

from metatrack import commands
from metatrack.errors import ValidationError
from metatrack.store import Store

NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc)


def _listdir_recursive(path):
    out = []
    for p in path.rglob("*"):
        if p.is_file():
            out.append(p)
    return out


# --- TC-N01: hostile agent ids are rejected, not sanitized ---------------


@pytest.mark.parametrize("bad_id", ["../x", "a/b", "a\\b", ""])
def test_record_event_rejects_hostile_agent_id(tmp_path, bad_id):
    store = Store(tmp_path)
    with pytest.raises(ValidationError) as exc:
        commands.record_event(store, bad_id, "start", None, "", now=NOW)
    assert exc.value.code == "bad_id"

    events_dir = tmp_path / ".tracker" / "events"
    if events_dir.exists():
        for f in _listdir_recursive(events_dir):
            assert f.parent == events_dir  # nothing escaped into a subdirectory
    # nothing written anywhere outside .tracker/events at all
    tracker_dir = tmp_path / ".tracker"
    if tracker_dir.exists():
        for f in _listdir_recursive(tracker_dir):
            assert ".." not in str(f)


def test_set_app_and_other_commands_do_not_accept_hostile_agent_id_as_check(tmp_path):
    store = Store(tmp_path)
    with pytest.raises(ValidationError) as exc:
        commands.record_tokens(store, "../escape", 1, 0, 0, None, "sonnet", now=NOW)
    assert exc.value.code == "bad_id"
    tokens_dir = tmp_path / ".tracker" / "tokens"
    assert not tokens_dir.exists() or list(tokens_dir.iterdir()) == []


# --- TC-N02: hostile check names are rejected -----------------------------


@pytest.mark.parametrize("bad_name", ["..", "a b", "../x", ""])
def test_record_check_rejects_hostile_name(tmp_path, bad_name):
    store = Store(tmp_path)
    with pytest.raises(ValidationError) as exc:
        commands.record_check(store, bad_name, "pass", "", now=NOW)
    assert exc.value.code == "bad_id"

    checks_dir = tmp_path / ".tracker" / "checks"
    assert not checks_dir.exists() or list(checks_dir.iterdir()) == []
