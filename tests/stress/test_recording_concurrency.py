"""Concurrent recording callers: tick and append_audio under the store lock."""

import threading
from datetime import datetime, timezone

from metatrack import recording as rec
from metatrack.store import Store

T0 = datetime(2026, 12, 5, 0, 0, 0, tzinfo=timezone.utc)
WEBM = b"\x1a\x45\xdf\xa3" + b"x" * 8


def run(n, fn):
    errs = []

    def w(i):
        try:
            fn(i)
        except Exception as e:  # noqa: BLE001
            errs.append(e)

    ts = [threading.Thread(target=w, args=(i,)) for i in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errs, errs


def test_concurrent_tick_writes_one_frame(tmp_path):
    store = Store(tmp_path)
    rid = rec.start(store, now=T0)["recording"]["id"]
    barrier = threading.Barrier(8)

    def go(_):
        barrier.wait()
        rec.tick(store, now=T0, snapshot_fn=lambda: {"hash": "h"})

    run(8, go)
    assert rec.get(store, rid)["states"] == 1
    assert len(rec.read_states(store, rid)) == 1


def test_concurrent_append_audio(tmp_path):
    store = Store(tmp_path)
    rid = rec.start(store, now=T0)["recording"]["id"]
    # first chunk fixes the mime and magic
    rec.append_audio(store, rid, WEBM, "audio/webm", now=T0)
    per, threads = 10, 8

    def go(i):
        for j in range(per):
            rec.append_audio(store, rid, bytes([i + 1]) * (j + 1), "audio/webm", now=T0)

    run(threads, go)
    m = rec.get(store, rid)
    files = list((store.recording_dir(rid) / "audio").iterdir())
    total = threads * per + 1
    assert m["audioChunks"] == len(files) == total
    assert m["audioBytes"] == m["bytes"] == sum(p.stat().st_size for p in files)
    assert sorted(p.name for p in files) == [f"{i:06d}.webm" for i in range(1, total + 1)]
