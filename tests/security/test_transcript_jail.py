"""TC-TX06..08. Transcript lookup stays in its jail; parsers return counts only."""

import builtins
import json
import os
from pathlib import Path

import pytest

from metatrack import transcripts
from metatrack.errors import PathEscape, ValidationError
from metatrack.transcripts import Homes

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "transcripts"


def _homes(tmp_path) -> Homes:
    return Homes(agy=tmp_path / "agy", claude=(tmp_path / "claude",))


@pytest.fixture
def opened(monkeypatch):
    seen: list[str] = []
    real_open = builtins.open

    def spy(file, *a, **kw):
        seen.append(str(file))
        return real_open(file, *a, **kw)

    monkeypatch.setattr(builtins, "open", spy)
    return seen


def test_tc_tx06_parsers_return_no_text():
    for name, parse in (("agy/basic.jsonl", transcripts.parse_antigravity),
                        ("claude/basic.jsonl", transcripts.parse_claude)):
        text = (FIX / name).read_text(encoding="utf-8")
        assert "SECRET-CANARY" in text
        got = parse(text.splitlines(keepends=True))
        assert set(got) == {"input", "cacheRead", "output", "turns", "contextUsed",
                            "contextPeak", "model", "lastAt"}
        assert "SECRET-CANARY" not in json.dumps(got)
        assert "/home/" not in json.dumps(got)


@pytest.mark.parametrize("rel", ["../outside.jsonl", "/etc/passwd", "a/../../outside.jsonl",
                                 "a\x00b", "a\\..\\b"])
def test_tc_tx07_transcript_outside_root_is_refused(tmp_path, rel, opened):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "outside.jsonl").write_text("{}\n")
    with pytest.raises(PathEscape) as e:
        transcripts.resolve_transcript(root, {"id": "a", "transcript": rel}, homes=_homes(tmp_path))
    assert e.value.code == "outside_jail"
    assert opened == []


def test_tc_tx07_symlink_under_root_pointing_out(tmp_path, opened):
    root = tmp_path / "root"
    root.mkdir()
    secret = tmp_path / "secret.jsonl"
    secret.write_text("{}\n")
    os.symlink(secret, root / "t.jsonl")
    with pytest.raises(PathEscape):
        transcripts.resolve_transcript(root, {"id": "a", "transcript": "t.jsonl"}, homes=_homes(tmp_path))
    assert opened == []


def test_tc_tx07_harness_symlink_leaving_home(tmp_path, opened):
    homes = _homes(tmp_path)
    secret = tmp_path / "secret.jsonl"
    secret.write_text("{}\n")
    proj = homes.claude[0] / "projects" / "p"
    proj.mkdir(parents=True)
    os.symlink(secret, proj / "s1.jsonl")
    with pytest.raises(PathEscape):
        transcripts.resolve_transcript(tmp_path, {"id": "a", "harness": "claude", "session": "s1"},
                                       homes=homes)
    logs = homes.agy / "brain" / "c1" / ".system_generated" / "logs"
    logs.mkdir(parents=True)
    os.symlink(secret, logs / "transcript.jsonl")
    with pytest.raises(PathEscape):
        transcripts.resolve_transcript(tmp_path, {"id": "a", "harness": "antigravity", "session": "c1"},
                                       homes=homes)
    assert opened == []


@pytest.mark.parametrize("session", ["../../x", "a/b", "", "x" * 129, "*", "s?", ".."])
def test_tc_tx08_bad_session_reads_nothing(tmp_path, session, opened):
    for harness in ("claude", "antigravity"):
        with pytest.raises(ValidationError) as e:
            transcripts.resolve_transcript(tmp_path, {"id": "a", "harness": harness, "session": session},
                                           homes=_homes(tmp_path))
        assert e.value.code == "bad_session"
    with pytest.raises(ValidationError):
        transcripts.resolve_transcript(tmp_path, {"id": "a", "conversationId": "../../x"},
                                       homes=_homes(tmp_path))
    assert opened == []
