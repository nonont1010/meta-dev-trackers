import os

from metatrack import loc


def test_count_loc_basic(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("line1\nline2\n", encoding="utf-8")
    (tmp_path / "src" / "b.py").write_text("line1\nline2\nline3", encoding="utf-8")  # no trailing newline
    n = loc.count_loc(tmp_path, ["src/"])
    assert n == 5


def test_count_loc_single_file_entry(tmp_path):
    (tmp_path / "README.md").write_text("one\ntwo\nthree\n", encoding="utf-8")
    n = loc.count_loc(tmp_path, ["README.md"])
    assert n == 3


def test_count_loc_skips_large_file(tmp_path):
    (tmp_path / "src").mkdir()
    big = tmp_path / "src" / "big.txt"
    big.write_bytes(b"x" * (loc.MAX_FILE_BYTES + 1))
    small = tmp_path / "src" / "small.txt"
    small.write_text("a\nb\n", encoding="utf-8")
    n = loc.count_loc(tmp_path, ["src/"])
    assert n == 2


def test_count_loc_missing_dir_is_zero(tmp_path):
    n = loc.count_loc(tmp_path, ["does-not-exist/"])
    assert n == 0


# --- TC-O02: symlink dir outside root is not followed; 5001 files stops at 5000 --


def test_count_loc_symlink_not_followed_and_file_cap(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret line\n", encoding="utf-8")

    escape = root / "escape"
    try:
        os.symlink(outside, escape, target_is_directory=True)
    except (OSError, NotImplementedError):
        escape = None  # symlinks unsupported on this filesystem; test the cap only

    big_dir = root / "src"
    big_dir.mkdir()
    for i in range(5001):
        (big_dir / f"f{i}.txt").write_text("one line\n", encoding="utf-8")

    owns = ["src/"]
    if escape is not None:
        owns.append("escape/")

    n = loc.count_loc(root, owns)
    # exactly 5000 files counted, one line each, regardless of the symlinked dir
    assert n == 5000


def test_count_loc_rejects_dotdot_entry(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "f.txt").write_text("line\n", encoding="utf-8")
    n = loc.count_loc(root, ["../outside/"])
    assert n == 0
