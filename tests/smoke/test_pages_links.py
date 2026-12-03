"""docs/index.html relative links and scripts resolve on disk."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "docs" / "index.html"


def test_pages_relative_links_exist():
    html = INDEX.read_text(encoding="utf-8")
    assert (ROOT / "docs" / "assets" / "js" / "md-viewer.js").is_file()
    assert (ROOT / "docs" / ".nojekyll").is_file()
    for attr in re.findall(r'(?:src|href)="([^"#]+)"', html):
        if attr.startswith(("http://", "https://", "mailto:", "javascript:")):
            continue
        if attr.startswith("?doc="):
            continue
        target = (INDEX.parent / attr).resolve()
        assert target.exists(), f"Broken link in docs/index.html: {attr}"
