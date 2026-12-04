"""TC-SND01..05. Studio tables, presets, and the mix."""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from metatrack import commands, studio
from metatrack.errors import ValidationError
from metatrack.store import Store
from metatrack.web import _post_presets

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[2]


def test_tc_snd01_episode_scales_exist_and_js_matches():
    assert len(studio.SCALES) == 22
    assert len(studio.EPISODES) == 6
    for episode in studio.EPISODES.values():
        assert episode["scale"] in studio.SCALES
    script = (ROOT / "src" / "metatrack" / "resources" / "studio.js").read_text(encoding="utf-8")
    assert "!reducedMotion && gestured" in script
    assert "AudioContext" in script
    assert "createDynamicsCompressor" in script
    assert "playWhistlerSweep" in script
    assert "chMelody" in script
    page = (ROOT / "src" / "metatrack" / "resources" / "index.html").read_text(encoding="utf-8")
    assert 'id="timeline"' in page
    for scale_id in studio.SCALES:
        assert f'"{scale_id}"' in script
    for episode_id in studio.EPISODES:
        assert f'"{episode_id}"' in script
    for name in ("cli.py", "tui.py", "gui.py"):
        assert "AudioContext" not in (ROOT / "src" / "metatrack" / name).read_text(encoding="utf-8")


def test_tc_snd02_preset_upsert_keeps_the_other_name(tmp_path):
    store = Store(tmp_path)
    commands.save_preset(store, {"name": "A", "episode": "glass_minimal", "tempo": 100}, now=NOW)
    commands.save_preset(store, {"name": "B", "episode": "zen_garden"}, now=NOW)
    commands.save_preset(store, {"name": "A", "episode": "glass_minimal", "tempo": 140}, now=NOW)
    presets = commands.list_presets(store)["presets"]
    assert [row["name"] for row in presets] == ["A", "B"]
    saved = next(row for row in presets if row["name"] == "A")
    assert saved["tempo"] == 140
    assert saved["scale"] == "lydian"


def test_tc_snd03_delete_builtin_does_not_touch_the_file(tmp_path):
    store = Store(tmp_path)
    commands.save_preset(store, {"name": "A", "episode": "glass_minimal"}, now=NOW)
    path = tmp_path / ".tracker" / "sound-presets.json"
    before = path.read_bytes()
    with pytest.raises(ValidationError) as caught:
        commands.delete_preset(store, "magnetosphere", now=NOW)
    assert caught.value.code == "bad_preset"
    assert path.read_bytes() == before


def test_tc_snd04_play_allowed():
    assert studio.play_allowed(True, True) is False
    assert studio.play_allowed(False, False) is False
    assert studio.play_allowed(False, True) is True


def test_tc_snd05_mix_from_running_and_blocked():
    mix = studio.mix_from_snapshot(
        {"counts": {"running": 2, "blocked": 1, "failed": 0, "done": 0}, "progress": 40}
    )
    assert mix["melody"] > mix["drone"]
    assert 48 <= mix["tempo"] <= 160


def test_preset_array_replace_is_rejected(tmp_path):
    store = Store(tmp_path)
    with pytest.raises(ValidationError) as caught:
        _post_presets(store, {"presets": [{"name": "A"}]}, NOW)
    assert caught.value.code == "bad_preset"
