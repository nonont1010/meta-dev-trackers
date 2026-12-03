"""TC-DOC01 and TC-DOC03. The book index and safe markdown links."""

from metatrack import commands
from metatrack.docs import render_markdown
from metatrack.store import Store


def test_tc_doc01_nested_markdown_and_readme_are_indexed(tmp_path):
    store = Store(tmp_path)
    (tmp_path / "README.md").write_text("# Read me\n\n## Start\n", encoding="utf-8")
    adr = tmp_path / "docs" / "adr"
    adr.mkdir(parents=True)
    (adr / "001.md").write_text("# Decision\n\n## Context\n\n### Detail\n", encoding="utf-8")
    rows = {row["path"]: row for row in commands.list_docs(store)["docs"]}
    assert set(rows) == {"README.md", "docs/adr/001.md"}
    headings = [item["text"] for item in rows["docs/adr/001.md"]["headings"]]
    assert headings == ["Decision", "Context", "Detail"]


def test_tc_doc03_javascript_link_is_not_an_href():
    rendered = render_markdown("[x](javascript:alert(1))")
    assert 'href="javascript:' not in rendered
    assert "<script" not in render_markdown("<script>alert(1)</script>")
