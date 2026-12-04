"""TC-TX09, TC-TX10, TC-TX12, TC-TX17-pre. scrape writes token samples; lastSeen and quiet."""

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from metatrack import commands, model, transcripts
from metatrack.errors import NotFound
from metatrack.store import Store
from metatrack.transcripts import Homes

UTC = timezone.utc
NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)
FIX = Path(__file__).resolve().parents[1] / "fixtures" / "transcripts"


def _setup(tmp_path, agents):
    root = tmp_path / "root"
    root.mkdir()
    store = Store(root)
    commands.init_project(store, "P", force=True, now=NOW)
    plan = store.load_plan()
    plan["agents"] = agents
    store.save_plan(plan)
    homes = Homes(agy=tmp_path / "agy", claude=(tmp_path / "claude",))
    logs = homes.agy / "brain" / "c1" / ".system_generated" / "logs"
    logs.mkdir(parents=True)
    shutil.copy(FIX / "agy" / "basic.jsonl", logs / "transcript.jsonl")
    proj = homes.claude[0] / "projects" / "-work"
    proj.mkdir(parents=True)
    shutil.copy(FIX / "claude" / "basic.jsonl", proj / "s1.jsonl")
    return store, homes


def _tok(store, aid):
    return json.loads((store.root / ".tracker" / "tokens" / f"{aid}.json").read_text())


def test_scrape_writes_both_harnesses(tmp_path):
    store, homes = _setup(tmp_path, [
        {"id": "g", "conversationId": "c1"},
        {"id": "c", "harness": "claude", "session": "s1", "model": "sonnet"},
    ])
    res = commands.scrape(store, homes=homes, now=NOW)
    assert sorted(res["written"]) == ["c", "g"]
    g = _tok(store, "g")
    assert (g["input"], g["cacheRead"], g["output"], g["turns"]) == (1400, 2000, 200, 3)
    assert g["source"] == "transcript" and g["lastAt"] == "2026-12-02T01:00:30.000Z"
    c = _tok(store, "c")
    assert (c["input"], c["output"], c["model"]) == (615, 100, "claude-sonnet-5-5")
    snap = commands.snapshot(store, now=NOW)
    row = {a["id"]: a for a in snap["agents"]}["c"]
    assert row["tokens"]["source"] == "transcript"
    assert row["tokens"]["turns"] == 2 and row["tokens"]["contextPeak"] == 2605


def test_tc_tx09_manual_sample_is_kept_unless_forced(tmp_path):
    store, homes = _setup(tmp_path, [{"id": "g", "conversationId": "c1"}])
    commands.record_tokens(store, "g", 1, 2, 3, None, "flash", now=NOW)
    assert _tok(store, "g")["source"] == "manual"
    res = commands.scrape(store, homes=homes, now=NOW)
    assert res["skipped"] == [{"id": "g", "reason": "manual"}]
    assert _tok(store, "g")["input"] == 1
    res = commands.scrape(store, homes=homes, force=True, now=NOW)
    assert res["written"] == ["g"]
    assert _tok(store, "g")["source"] == "transcript"


def test_sample_without_source_counts_as_manual(tmp_path):
    store, homes = _setup(tmp_path, [{"id": "g", "conversationId": "c1"}])
    store.write_tokens({"agent": "g", "input": 9, "cacheRead": 0, "output": 0})
    assert commands.scrape(store, homes=homes, now=NOW)["skipped"] == [{"id": "g", "reason": "manual"}]


def test_tc_tx10_second_scrape_is_unchanged(tmp_path):
    store, homes = _setup(tmp_path, [{"id": "g", "conversationId": "c1"}])
    commands.scrape(store, homes=homes, now=NOW)
    path = store.root / ".tracker" / "tokens" / "g.json"
    before = (path.stat().st_mtime_ns, commands.snapshot(store, now=NOW)["hash"])
    later = NOW + timedelta(minutes=5)
    res = commands.scrape(store, homes=homes, now=later)
    assert res["unchanged"] == ["g"] and res["written"] == []
    assert path.stat().st_mtime_ns == before[0]
    assert commands.snapshot(store, now=NOW)["hash"] == before[1]


def test_skip_reasons(tmp_path, monkeypatch):
    store, homes = _setup(tmp_path, [
        {"id": "none"},
        {"id": "gone", "harness": "claude", "session": "missing"},
        {"id": "esc", "transcript": "../x.jsonl"},
        {"id": "bad", "harness": "codex", "session": "s"},
        {"id": "big", "conversationId": "c1"},
    ])
    monkeypatch.setattr(transcripts, "MAX_TRANSCRIPT", 10)
    res = commands.scrape(store, homes=homes, now=NOW)
    assert res["written"] == []
    assert res["skipped"] == [
        {"id": "none", "reason": "no_link"},
        {"id": "gone", "reason": "not_found"},
        {"id": "esc", "reason": "outside_jail"},
        {"id": "bad", "reason": "bad_link"},
        {"id": "big", "reason": "too_large"},
    ]


def test_scrape_one_agent_and_unknown(tmp_path):
    store, homes = _setup(tmp_path, [{"id": "g", "conversationId": "c1"},
                                     {"id": "c", "harness": "claude", "session": "s1"}])
    assert commands.scrape(store, agent_id="c", homes=homes, now=NOW)["written"] == ["c"]
    with pytest.raises(NotFound) as e:
        commands.scrape(store, agent_id="zz", homes=homes, now=NOW)
    assert e.value.code == "unknown_agent"


def test_transcript_path_format_is_sniffed(tmp_path):
    store, homes = _setup(tmp_path, [{"id": "a", "transcript": "logs/a.jsonl"},
                                     {"id": "b", "transcript": "logs/b.jsonl"}])
    (store.root / "logs").mkdir()
    shutil.copy(FIX / "agy" / "basic.jsonl", store.root / "logs" / "a.jsonl")
    shutil.copy(FIX / "claude" / "basic.jsonl", store.root / "logs" / "b.jsonl")
    commands.scrape(store, homes=homes, now=NOW)
    assert _tok(store, "a")["input"] == 1400
    assert _tok(store, "b")["input"] == 615


def test_no_plan_is_not_found(tmp_path):
    with pytest.raises(NotFound) as e:
        commands.scrape(Store(tmp_path), homes=Homes(tmp_path, ()), now=NOW)
    assert e.value.code == "no_plan"


def test_tc_tx12_last_seen_and_quiet(tmp_path):
    store, homes = _setup(tmp_path, [{"id": "g"}])
    t_event = NOW - timedelta(minutes=30)
    commands.record_event(store, "g", "start", None, "go", now=t_event)
    store.write_tokens({"agent": "g", "input": 1, "cacheRead": 0, "output": 0, "source": "transcript",
                        "lastAt": model.timestr(NOW - timedelta(minutes=20))})
    row = commands.snapshot(store, now=NOW)["agents"][0]
    assert row["lastSeen"] == model.timestr(NOW - timedelta(minutes=20))
    assert model.is_quiet(row, NOW) is True
    assert model.is_quiet(row, NOW - timedelta(minutes=10)) is False
    assert model.is_quiet({**row, "state": "done"}, NOW) is False
    assert model.is_quiet({**row, "lastSeen": None}, NOW) is False


def test_last_seen_without_tokens_is_last_t(tmp_path):
    store, _ = _setup(tmp_path, [{"id": "g"}])
    commands.record_event(store, "g", "start", None, "go", now=NOW)
    row = commands.snapshot(store, now=NOW)["agents"][0]
    assert row["lastSeen"] == row["lastT"] == model.timestr(NOW)
