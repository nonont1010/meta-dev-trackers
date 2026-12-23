"""Scan security: argv lists, no shell, subprocess confined, no network facts."""

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from metatrack import hosts

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
SRC = Path(__file__).resolve().parents[2] / "src" / "metatrack"


def test_subprocess_runner_kwargs(monkeypatch):
    seen = {}

    def fake_run(argv, **kw):
        seen["argv"], seen["kw"] = argv, kw
        return subprocess.CompletedProcess(argv, 0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert hosts.SubprocessRunner().run(["docker", "ps"], 5) == (0, "ok")
    assert isinstance(seen["argv"], list)
    kw = seen["kw"]
    assert kw["shell"] is False and kw["timeout"] == 5 and kw["stdin"] == subprocess.DEVNULL
    assert kw["env"]["LC_ALL"] == "C" and kw["capture_output"] and kw["text"]


def test_timeout_maps(monkeypatch):
    def boom(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 5)

    monkeypatch.setattr(subprocess, "run", boom)
    try:
        hosts.SubprocessRunner().run(["docker", "ps"], 5)
    except TimeoutError:
        return
    raise AssertionError("no TimeoutError")


def test_only_hosts_imports_subprocess():
    users = sorted(
        p.name for p in SRC.rglob("*.py")
        if re.search(r"^\s*(import subprocess|from subprocess)", p.read_text(), re.M)
    )
    assert users == ["hosts.py", "mp4.py"]


def test_mp4_subprocess_is_safe():
    text = (SRC / "mp4.py").read_text(encoding="utf-8")
    assert "shell=True" not in text
    assert "shell=False" in text
    assert "stdin=subprocess.DEVNULL" in text


class R:
    def run(self, argv, timeout):
        if argv[:2] == ["docker", "ps"]:
            row = {"ID": "a" * 12, "Names": "web", "Ports": "0.0.0.0:80->80/tcp",
                   "Networks": "10.0.0.5", "Labels": "ip=192.168.1.9", "Mounts": "/home/x:/data",
                   "Command": "sh -c 'curl 10.1.2.3'"}
            return 0, json.dumps(row)
        if argv[:2] == ["docker", "inspect"]:
            return 0, "linux/amd64"
        raise FileNotFoundError(argv[0])


def test_records_have_no_ips_or_extras():
    r = hosts.scan_host(R(), parent="box1", now=NOW)
    text = json.dumps(r)
    assert not re.search(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", text)
    for bad in ("Ports", "Mounts", "Labels", "curl", "/home"):
        assert bad not in text
