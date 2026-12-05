"""TC-TOPO03. Parent cycles and deep chains never recurse or loop."""

from metatrack.model import topology, tree_lines


def h(hid, parent):
    return {"id": hid, "kind": "vm", "parent": parent, "arch": "x86_64", "os": "linux"}


def ids(nodes, out=None):
    out = [] if out is None else out
    stack = list(nodes)
    while stack:
        n = stack.pop()
        out.append(n["host"])
        stack.extend(n["children"])
    return out


def test_tc_topo03_two_cycle():
    roots = topology({"hosts": [h("A", "B"), h("B", "A")], "agents": []})
    assert [r["host"] for r in roots] == ["A"] and roots[0]["cycle"] is True
    assert [c["host"] for c in roots[0]["children"]] == ["B"]


def test_cycle_with_tail_and_self_loop_in_data():
    hosts = [h("a", "b"), h("b", "c"), h("c", "a"), h("tail", "b"), h("z", "z")]
    roots = topology({"hosts": hosts, "agents": []})
    assert sorted(ids(roots)) == sorted(x["id"] for x in hosts)
    assert {r["host"] for r in roots if r.get("cycle")} == {"a", "z"}


def test_deep_chain_no_recursion_limit():
    n = 5000
    hosts = [h(f"h{i}", f"h{i - 1}" if i else None) for i in range(n)]
    roots = topology({"hosts": hosts, "agents": []})
    assert len(roots) == 1 and len(ids(roots)) == n
    assert len(tree_lines(roots)) == n
