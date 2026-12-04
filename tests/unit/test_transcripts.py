"""TC-TX01..05, TC-TX11. Transcript parsers and transcript lookup (Wave E step 1)."""

import json
from pathlib import Path

import pytest

from metatrack import transcripts
from metatrack.errors import ValidationError
from metatrack.transcripts import Homes

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "transcripts"


def lines(name: str):
    return (FIX / name).read_text(encoding="utf-8").splitlines(keepends=True)


def test_tc_tx01_antigravity_dedupes_step_index_and_skips_bad_lines():
    got = transcripts.parse_antigravity(lines("agy/basic.jsonl"))
    assert got == {
        "input": 1400,
        "cacheRead": 2000,
        "output": 200,
        "turns": 3,
        "contextUsed": 1200,
        "contextPeak": 1200,
        "model": "gemini-4-hydrogen-high",
        "lastAt": "2026-12-02T01:00:30.000Z",
    }


def test_tc_tx02_claude_counts_one_message_once_and_folds_cache_writes():
    got = transcripts.parse_claude(lines("claude/basic.jsonl"))
    assert got["turns"] == 2
    assert got["input"] == 510 + 105
    assert got["cacheRead"] == 2000 + 2500
    assert got["output"] == 100
    assert got["contextUsed"] == 2605
    assert got["contextPeak"] == 2605
    assert got["lastAt"] == "2026-12-03T10:00:10.000Z"


def test_tc_tx03_claude_ignores_synthetic_model():
    got = transcripts.parse_claude(lines("claude/basic.jsonl"))
    assert got["model"] == "claude-sonnet-5-5"


def _agy(step, **kw):
    return json.dumps({"step_index": step, **kw}) + "\n"


def _claude(mid, usage, model="claude-opus-5-5"):
    return json.dumps({"type": "assistant", "message": {"id": mid, "model": model, "usage": usage}}) + "\n"


def test_tc_tx04_bad_counts_read_as_zero():
    agy = [
        _agy(1, input_tokens=-5, cache_read_tokens=1.5, output_tokens=True),
        _agy(2, input_tokens="7", cache_read_tokens=None, output_tokens=9),
        _agy(3, input_tokens=10 ** 30 * 0 + 4),
    ]
    got = transcripts.parse_antigravity(agy)
    assert (got["input"], got["cacheRead"], got["output"], got["turns"]) == (4, 0, 9, 3)

    cl = [_claude("a", {"input_tokens": -1, "cache_read_input_tokens": 2.0, "output_tokens": False,
                        "cache_creation_input_tokens": "x"}),
          _claude("b", {"input_tokens": 3, "output_tokens": 4}),
          json.dumps({"type": "assistant", "message": {"id": "c", "usage": "nope"}}) + "\n",
          json.dumps({"type": "assistant", "message": "nope"}) + "\n",
          json.dumps([1, 2, 3]) + "\n"]
    got = transcripts.parse_claude(cl)
    assert (got["input"], got["cacheRead"], got["output"], got["turns"]) == (3, 0, 4, 2)


def test_tc_tx05_context_used_is_last_turn_and_peak_is_max():
    agy = [_agy(i, input_tokens=n) for i, n in enumerate((100, 900, 300))]
    got = transcripts.parse_antigravity(agy)
    assert (got["contextUsed"], got["contextPeak"]) == (300, 900)

    cl = [_claude(f"m{i}", {"input_tokens": n}) for i, n in enumerate((100, 900, 300))]
    got = transcripts.parse_claude(cl)
    assert (got["contextUsed"], got["contextPeak"]) == (300, 900)


def test_empty_input_is_all_zero():
    for parse in (transcripts.parse_antigravity, transcripts.parse_claude):
        assert parse([]) == {"input": 0, "cacheRead": 0, "output": 0, "turns": 0,
                             "contextUsed": 0, "contextPeak": 0, "model": "", "lastAt": None}


def test_unparseable_and_offset_timestamps():
    assert transcripts.parse_antigravity([_agy(1, created_at="yesterday")])["lastAt"] is None
    got = transcripts.parse_antigravity([_agy(1, created_at="2026-12-02T03:00:00.5+02:00")])
    assert got["lastAt"] == "2026-12-02T01:00:00.500Z"


# -- lookup ---------------------------------------------------------------


def _homes(tmp_path) -> Homes:
    agy = tmp_path / "home" / ".gemini" / "antigravity-cli"
    c1 = tmp_path / "home" / ".claude"
    c2 = tmp_path / "home" / ".claude-pro"
    return Homes(agy=agy, claude=(c1, c2))


def _touch(p: Path, text: str = "{}\n") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def test_tc_tx11_gantt_conversation_id_is_antigravity(tmp_path):
    homes = _homes(tmp_path)
    want = _touch(homes.agy / "brain" / "abc-123" / ".system_generated" / "logs" / "transcript.jsonl")
    got = transcripts.resolve_transcript(tmp_path / "root", {"id": "a", "conversationId": "abc-123"}, homes=homes)
    assert got == want.resolve()


def test_claude_session_searches_homes_in_order(tmp_path):
    homes = _homes(tmp_path)
    second = _touch(homes.claude[1] / "projects" / "-work-proj" / "s1.jsonl")
    agent = {"id": "a", "harness": "claude", "session": "s1"}
    assert transcripts.resolve_transcript(tmp_path, agent, homes=homes) == second.resolve()
    first = _touch(homes.claude[0] / "projects" / "-other" / "s1.jsonl")
    assert transcripts.resolve_transcript(tmp_path, agent, homes=homes) == first.resolve()


def test_transcript_path_under_root(tmp_path):
    root = tmp_path / "root"
    want = _touch(root / "logs" / "t.jsonl")
    got = transcripts.resolve_transcript(root, {"id": "a", "transcript": "logs/t.jsonl"}, homes=_homes(tmp_path))
    assert got == want.resolve()


def test_unlinked_or_missing_is_none(tmp_path):
    homes = _homes(tmp_path)
    assert transcripts.resolve_transcript(tmp_path, {"id": "a"}, homes=homes) is None
    assert transcripts.resolve_transcript(
        tmp_path, {"id": "a", "harness": "claude", "session": "nope"}, homes=homes) is None
    assert transcripts.resolve_transcript(
        tmp_path, {"id": "a", "transcript": "missing.jsonl"}, homes=homes) is None


def test_bad_harness(tmp_path):
    with pytest.raises(ValidationError) as e:
        transcripts.resolve_transcript(tmp_path, {"id": "a", "harness": "codex", "session": "s"},
                                       homes=_homes(tmp_path))
    assert e.value.code == "bad_harness"
    with pytest.raises(ValidationError) as e:
        transcripts.resolve_transcript(tmp_path, {"id": "a", "session": "s"}, homes=_homes(tmp_path))
    assert e.value.code == "bad_harness"


def test_homes_from_env(tmp_path):
    home = tmp_path / "h"
    (home / ".claude" / "projects").mkdir(parents=True)
    (home / ".claude-ultra" / "projects").mkdir(parents=True)
    (home / ".claude-empty").mkdir(parents=True)
    got = transcripts.homes_from_env({"HOME": str(home)})
    assert got.agy == home / ".gemini" / "antigravity-cli"
    assert got.claude == (home / ".claude", home / ".claude-ultra")

    got = transcripts.homes_from_env({"HOME": str(home), "TRACKER_AGY_HOME": "/x/agy",
                                      "TRACKER_CLAUDE_HOMES": "/a:/b::"})
    assert got.agy == Path("/x/agy")
    assert got.claude == (Path("/a"), Path("/b"))
