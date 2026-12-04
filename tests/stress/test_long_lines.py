"""TC-TX16. A line over 8 MiB is skipped without being held whole; later lines still count."""

import json

from metatrack import transcripts


def test_tc_tx16_huge_line_is_skipped(tmp_path):
    p = tmp_path / "t.jsonl"
    with open(p, "w", encoding="utf-8") as f:
        f.write(json.dumps({"step_index": 1, "input_tokens": 5}) + "\n")
        f.write('{"step_index": 2, "input_tokens": 1000, "pad": "' + "x" * (9 * 1024 * 1024) + '"}\n')
        f.write(json.dumps({"step_index": 3, "input_tokens": 7}) + "\n")
        f.write(json.dumps({"step_index": 4, "input_tokens": 11}))  # no trailing newline
    got = transcripts.parse_antigravity(transcripts.read_lines(p))
    assert got["turns"] == 3
    assert got["input"] == 23


def test_read_lines_chunks_stay_bounded(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_bytes(b"a" * (transcripts.MAX_LINE + 10) + b"\nok\n\xff\xfe\n")
    out = list(transcripts.read_lines(p))
    assert out == ["ok\n", "��\n"]
    assert all(len(s) <= transcripts.MAX_LINE for s in out)
