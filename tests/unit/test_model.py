from datetime import datetime, timezone

import pytest

from metatrack import model
from metatrack.errors import ValidationError

UTC = timezone.utc


def test_timestr_format():
    dt = datetime(2026, 12, 2, 3, 4, 5, 6000, tzinfo=UTC)
    assert model.timestr(dt) == "2026-12-02T03:04:05.006Z"


def test_timestr_parse_time_roundtrip():
    dt = datetime(2026, 1, 1, 0, 0, 1, 500000, tzinfo=UTC)
    s = model.timestr(dt)
    back = model.parse_time(s)
    assert back == dt


# --- TC-B05: id length boundaries -------------------------------------


def test_validate_id_length_one_ok():
    assert model.validate_id("a", field="agent") == "a"


def test_validate_id_length_64_ok():
    value = "a" * 64
    assert model.validate_id(value, field="agent") == value


def test_validate_id_length_65_bad():
    value = "a" * 65
    with pytest.raises(ValidationError) as exc:
        model.validate_id(value, field="agent")
    assert exc.value.code == "bad_id"


def test_validate_id_leading_dot_bad():
    with pytest.raises(ValidationError) as exc:
        model.validate_id(".x", field="agent")
    assert exc.value.code == "bad_id"


# --- TC-B06: unicode msg kept, unicode id rejected ----------------------


def test_validate_id_rejects_unicode():
    with pytest.raises(ValidationError) as exc:
        model.validate_id("héllo", field="agent")
    assert exc.value.code == "bad_id"


def test_unicode_message_survives_derive_agent():
    events = [
        {"t": "2026-01-01T00:00:00.000Z", "agent": "a", "state": "note", "pct": None, "msg": "héllo 👋"},
    ]
    derived = model.derive_agent(events)
    assert derived["lastMsg"] == "héllo 👋"


# --- id rejection: no sanitizing, "../" style ids are simply rejected ----


@pytest.mark.parametrize("bad", ["../x", "a/b", "a\\b", "", "a b"])
def test_validate_id_rejects_path_like(bad):
    with pytest.raises(ValidationError) as exc:
        model.validate_id(bad, field="agent")
    assert exc.value.code == "bad_id"


# --- TC-N11 (python half): safe_href ------------------------------------


def test_safe_href_https():
    assert model.safe_href("https://example.test") == "https://example.test"


def test_safe_href_http():
    assert model.safe_href("http://example.test") == "http://example.test"


def test_safe_href_single_slash():
    assert model.safe_href("/dashboard") == "/dashboard"


def test_safe_href_rejects_double_slash():
    assert model.safe_href("//evil.test") is None


def test_safe_href_rejects_javascript():
    assert model.safe_href("javascript:alert(1)") is None


def test_safe_href_rejects_empty():
    assert model.safe_href("") is None


def test_safe_href_rejects_non_string():
    assert model.safe_href(None) is None


# --- new_plan -------------------------------------------------------------


def test_new_plan_basic():
    now = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)
    plan = model.new_plan("Demo", now)
    assert plan["project"] == "Demo"
    assert plan["startedAt"] == model.timestr(now)
    assert plan["agents"] == []
    assert plan["phases"] == []


def test_new_plan_empty_name_raises():
    now = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)
    with pytest.raises(ValidationError) as exc:
        model.new_plan("", now)
    assert exc.value.code == "empty_name"


def test_new_plan_long_name_ok():
    now = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)
    name = "x" * 200
    plan = model.new_plan(name, now)
    assert plan["project"] == name


# --- normalize_tasks --------------------------------------------------


def test_normalize_tasks_list_form():
    tasks = model.normalize_tasks([{"id": "t1", "title": "Task 1"}])
    assert tasks == [{"id": "t1", "title": "Task 1", "model": ""}]


def test_normalize_tasks_dict_form():
    tasks = model.normalize_tasks({"tasks": [["t1", "Task 1", "sonnet"]]})
    assert tasks == [{"id": "t1", "title": "Task 1", "model": "sonnet"}]


def test_normalize_tasks_empty_raises():
    with pytest.raises(ValidationError) as exc:
        model.normalize_tasks([])
    assert exc.value.code == "empty_tasks"


def test_normalize_tasks_duplicate_raises():
    with pytest.raises(ValidationError) as exc:
        model.normalize_tasks([{"id": "t1", "title": "a"}, {"id": "t1", "title": "b"}])
    assert exc.value.code == "duplicate_id"


def test_normalize_tasks_bad_id_raises():
    with pytest.raises(ValidationError) as exc:
        model.normalize_tasks([{"id": "../x", "title": "a"}])
    assert exc.value.code == "bad_id"


# --- resolve_tier / pricing basics (full pinned numbers live in test_tokens) --


def test_resolve_tier_actual_wins():
    assert model.resolve_tier("claude-opus-4-7", "sonnet") == "opus-4-7"


def test_resolve_tier_falls_back():
    assert model.resolve_tier("some-unknown-model", "sonnet") == "sonnet-5-5"


def test_resolve_tier_default_flash():
    assert model.resolve_tier("", "") == "flash"
