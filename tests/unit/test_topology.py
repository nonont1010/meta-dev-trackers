"""TC-TOPO01, TC-TOPO02. The host tree from a snapshot."""

from metatrack.model import topology, tree_lines

T = "2026-12-05T12:00:00.000Z"


def snap(hosts, agents, server_time=T):
    return {"serverTime": server_time, "hosts": hosts, "agents": agents}


def host(hid, kind="metal", parent=None, last=T, **kw):
    return {"id": hid, "kind": kind, "parent": parent, "arch": "x86_64", "os": "linux", "lastSeen": last, **kw}


def agent(aid, h=None, state="running", pct=10, seen=T):
    return {"id": aid, "host": h, "state": state, "pct": pct, "lastSeen": seen}


def shape(nodes):
    return [(n["host"], shape(n["children"])) for n in nodes]


def test_tc_topo01_tree_and_unplaced():
    s = snap([host("box"), host("vm1", "vm", "box"), host("c2", "container", "vm1"), host("c1", "container", "vm1")],
             [agent("a", "box"), agent("b", "vm1"), agent("c", "c1"), agent("d", "c2"), agent("e")])
    roots = topology(s)
    assert shape(roots) == [("box", [("vm1", [("c1", []), ("c2", [])])]), ("unplaced", [])]
    assert roots[0]["agents"] == [{"id": "a", "state": "running", "pct": 10}]
    assert roots[-1]["unplaced"] and [a["id"] for a in roots[-1]["agents"]] == ["e"]
    assert tree_lines(roots) == [
        "box metal x86_64 linux  a(running 10%)",
        "  vm1 vm x86_64 linux  b(running 10%)",
        "    c1 container x86_64 linux  c(running 10%)",
        "    c2 container x86_64 linux  d(running 10%)",
        "unplaced  e(running 10%)",
    ]


def test_tc_topo02_orphan():
    roots = topology(snap([host("c1", "container", "gone")], []))
    assert shape(roots) == [("c1", [])] and roots[0]["orphan"] is True


def test_unregistered_host_named_by_an_agent():
    roots = topology(snap([], [agent("a", "ghost")]))
    assert roots[0]["host"] == "ghost" and roots[0]["registered"] is False and roots[0]["kind"] == "unknown"
    assert tree_lines(roots) == ["ghost unknown unknown other unregistered  a(running 10%)"]


def test_quiet_from_server_time_not_cloud():
    s = snap([host("old", last="2026-12-05T11:30:00.000Z"), host("new", last="2026-12-05T11:50:00.000Z"),
              host("aws", "cloud", last=None), host("rem", remote=True)], [])
    nodes = {n["host"]: n for n in topology(s)}
    assert nodes["old"]["quiet"] and not nodes["new"]["quiet"] and not nodes["aws"]["quiet"]
    assert nodes["rem"]["remote"]
    assert tree_lines([nodes["old"]]) == ["old metal x86_64 linux quiet"]


def test_agent_seen_refreshes_host_quiet():
    s = snap([host("old", last="2026-12-05T11:00:00.000Z")], [agent("a", "old", seen="2026-12-05T11:59:00.000Z")])
    assert topology(s)[0]["quiet"] is False


def test_empty():
    assert topology({}) == []
