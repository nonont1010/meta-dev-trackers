"""An installed package needs a `meta-track` command and the web page's files."""

import importlib
import tomllib
from pathlib import Path

from metatrack import __version__

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "src" / "metatrack"
CONFIG = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_meta_track_script_points_at_a_callable():
    module, _, name = CONFIG["project"]["scripts"]["meta-track"].partition(":")
    assert callable(getattr(importlib.import_module(module), name))


def test_every_resource_file_is_packaged():
    globs = CONFIG["tool"]["setuptools"]["package-data"]["metatrack"]
    packaged = {path for pattern in globs for path in PACKAGE.glob(pattern)}
    shipped = {p for p in (PACKAGE / "resources").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    assert shipped and shipped <= packaged


def test_versions_match():
    assert CONFIG["project"]["version"] == __version__
