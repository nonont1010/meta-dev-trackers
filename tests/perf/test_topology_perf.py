"""TC-TOPO04. 2000 hosts, 10 levels: topology under 50 ms."""

import time

from metatrack.model import topology


def test_tc_topo04_2000_hosts():
    hosts, level = [], [None]
    i = 0
    for depth in range(10):
        nxt = []
        for _ in range(200):
            parent = level[i % len(level)]
            hid = f"h{i}"
            hosts.append({"id": hid, "kind": "vm", "parent": parent, "arch": "x86_64", "os": "linux",
                          "lastSeen": "2026-12-05T12:00:00.000Z"})
            nxt.append(hid)
            i += 1
        level = nxt
    agents = [{"id": f"a{k}", "host": f"h{k * 7 % 2000}", "state": "running", "pct": 1,
               "lastSeen": "2026-12-05T12:00:00.000Z"} for k in range(500)]
    s = {"serverTime": "2026-12-05T12:00:00.000Z", "hosts": hosts, "agents": agents}
    topology(s)
    best = min(_timed(s) for _ in range(5))
    assert best < 0.050, best


def _timed(s):
    t0 = time.perf_counter()
    topology(s)
    return time.perf_counter() - t0
