"""Keep the developer's own harness config out of the tests."""
import pytest

_CONFIG_VARS = (
    "CLAUDE_CONFIG_DIR",
    "CODEX_HOME",
    "XDG_CONFIG_HOME",
    "TRACKER_MCP_HOME",
    "TRACKER_CLAUDE_HOMES",
    "TRACKER_AGY_HOME",
)


@pytest.fixture(autouse=True)
def _no_real_harness_config(monkeypatch):
    for name in _CONFIG_VARS:
        monkeypatch.delenv(name, raising=False)
