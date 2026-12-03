"""Sound studio data, mix, and preset upsert. Audio playback stays in studio.js."""

from __future__ import annotations

from datetime import datetime

from metatrack.errors import NotFound, ValidationError
from metatrack.store import Store

ROOT_NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")

SCALES: dict[str, dict] = {
    "major": {"name": "Major (Ionian)", "group": "Western", "intervals": [0, 2, 4, 5, 7, 9, 11]},
    "minor": {"name": "Natural Minor (Aeolian)", "group": "Western", "intervals": [0, 2, 3, 5, 7, 8, 10]},
    "dorian": {"name": "Dorian", "group": "Western", "intervals": [0, 2, 3, 5, 7, 9, 10]},
    "lydian": {"name": "Lydian", "group": "Western", "intervals": [0, 2, 4, 6, 7, 9, 11]},
    "mixolydian": {"name": "Mixolydian", "group": "Western", "intervals": [0, 2, 4, 5, 7, 9, 10]},
    "harmonic_minor": {"name": "Harmonic Minor", "group": "Western", "intervals": [0, 2, 3, 5, 7, 8, 11]},
    "pentatonic_major": {"name": "Pentatonic Major", "group": "Western", "intervals": [0, 2, 4, 7, 9]},
    "pentatonic_minor": {"name": "Pentatonic Minor", "group": "Western", "intervals": [0, 3, 5, 7, 10]},
    "hirajoshi": {"name": "Hirajoshi (Japan)", "group": "East Asian", "intervals": [0, 2, 3, 7, 8]},
    "in_sen": {"name": "In Sen (Japan)", "group": "East Asian", "intervals": [0, 1, 5, 7, 10]},
    "yo": {"name": "Yo Scale (Japan)", "group": "East Asian", "intervals": [0, 2, 5, 7, 9]},
    "gong": {"name": "Gong Pentatonic (China)", "group": "East Asian", "intervals": [0, 2, 4, 7, 9]},
    "pelog": {"name": "Pelog (Indonesia)", "group": "East Asian", "intervals": [0, 1, 3, 7, 8]},
    "hijaz": {"name": "Hijaz", "group": "Middle Eastern", "intervals": [0, 1, 4, 5, 7, 8, 11]},
    "maqam_bayati": {"name": "Maqam Bayati (Microtonal)", "group": "Middle Eastern", "intervals": [0, 1.5, 3, 5, 7, 8.5, 10]},
    "maqam_rast": {"name": "Maqam Rast (Microtonal)", "group": "Middle Eastern", "intervals": [0, 2, 3.5, 5, 7, 9, 10.5]},
    "double_harmonic": {"name": "Double Harmonic (Byzantine)", "group": "Middle Eastern", "intervals": [0, 1, 4, 5, 7, 8, 11]},
    "hungarian_minor": {"name": "Hungarian Minor", "group": "Rich & Exotic", "intervals": [0, 2, 3, 6, 7, 8, 11]},
    "enigmatic": {"name": "Enigmatic", "group": "Rich & Exotic", "intervals": [0, 1, 4, 6, 8, 10, 11]},
    "prometheus": {"name": "Prometheus (Scriabin)", "group": "Rich & Exotic", "intervals": [0, 2, 4, 6, 9, 10]},
    "whole_tone": {"name": "Whole Tone", "group": "Rich & Exotic", "intervals": [0, 2, 4, 6, 8, 10]},
    "octatonic": {"name": "Octatonic (Half-Whole Dim)", "group": "Rich & Exotic", "intervals": [0, 2, 3, 5, 6, 8, 9, 11]},
}

EPISODES: dict[str, dict] = {
    "magnetosphere": {
        "id": "magnetosphere",
        "name": "Earth Magnetosphere / VLF Chorus",
        "scale": "prometheus",
        "root": "D",
        "octave": 4,
        "tempo": 72,
        "mix": {"melody": 0.25, "bubbles": 0.12, "magnetosphere": 0.85, "drone": 0.58},
        "reactivity": 0.78,
    },
    "glass_minimal": {
        "id": "glass_minimal",
        "name": "1970s Minimalist Glass Arpeggios",
        "scale": "lydian",
        "root": "C",
        "octave": 4,
        "tempo": 116,
        "mix": {"melody": 0.86, "bubbles": 0.08, "magnetosphere": 0.14, "drone": 0.45},
        "reactivity": 0.82,
    },
    "asmr_bubbles": {
        "id": "asmr_bubbles",
        "name": "ASMR Water & Bubbles",
        "scale": "pentatonic_major",
        "root": "G",
        "octave": 4,
        "tempo": 68,
        "mix": {"melody": 0.22, "bubbles": 0.90, "magnetosphere": 0.06, "drone": 0.32},
        "reactivity": 0.72,
    },
    "tron_1977": {
        "id": "tron_1977",
        "name": "Tron 1977 Analog Synth Grid",
        "scale": "dorian",
        "root": "A",
        "octave": 3,
        "tempo": 108,
        "mix": {"melody": 0.82, "bubbles": 0.06, "magnetosphere": 0.22, "drone": 0.68},
        "reactivity": 0.80,
    },
    "zen_garden": {
        "id": "zen_garden",
        "name": "East Asian Zen & Rain",
        "scale": "hirajoshi",
        "root": "E",
        "octave": 4,
        "tempo": 64,
        "mix": {"melody": 0.76, "bubbles": 0.42, "magnetosphere": 0.08, "drone": 0.42},
        "reactivity": 0.65,
    },
    "desert_oud": {
        "id": "desert_oud",
        "name": "Middle Eastern Oud & Drone",
        "scale": "maqam_bayati",
        "root": "D",
        "octave": 3,
        "tempo": 78,
        "mix": {"melody": 0.80, "bubbles": 0.10, "magnetosphere": 0.12, "drone": 0.72},
        "reactivity": 0.75,
    },
}

_MIX_KEYS = ("melody", "bubbles", "magnetosphere", "drone")
_PRESET_CAP = 100


def play_allowed(reduced_motion: bool, gestured: bool) -> bool:
    return (not reduced_motion) and gestured


def _count(counts: dict, key: str) -> int:
    value = counts.get(key, 0)
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, value)


def mix_from_snapshot(snapshot: dict) -> dict:
    counts = snapshot.get("counts") or {}
    running = _count(counts, "running")
    blocked = _count(counts, "blocked")
    failed = _count(counts, "failed")
    done = _count(counts, "done")
    progress = snapshot.get("progress") or 0
    try:
        progress_f = float(progress)
    except (TypeError, ValueError):
        progress_f = 0.0
    progress_f = max(0.0, min(100.0, progress_f))
    tempo = int(round(48 + (160 - 48) * (progress_f / 100.0)))
    return {
        "melody": round(min(1.0, running / 4), 4),
        "bubbles": round(min(1.0, done / 4), 4),
        "magnetosphere": round(min(1.0, 0.15 + failed * 0.25), 4),
        "drone": round(min(1.0, blocked / 4), 4),
        "tempo": tempo,
    }


def builtin_names() -> set[str]:
    names = set(EPISODES)
    for episode in EPISODES.values():
        names.add(episode["name"])
        names.add(f"Episode · {episode['name']}")
    return names


def _unit(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError("bad_preset", f"{label} must be a number from 0 to 1")
    number = float(value)
    if number < 0 or number > 1:
        raise ValidationError("bad_preset", f"{label} must be a number from 0 to 1")
    return number


def _bounded_int(value: object, lo: int, hi: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("bad_preset", f"{label} must be an integer {lo}..{hi}")
    if value < lo or value > hi:
        raise ValidationError("bad_preset", f"{label} must be an integer {lo}..{hi}")
    return value


def normalize_preset(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValidationError("bad_preset", "preset must be an object")
    name = raw.get("name")
    if not isinstance(name, str) or not (1 <= len(name) <= 80) or "\n" in name or "\r" in name:
        raise ValidationError("bad_preset", "preset name must be 1..80 characters with no newlines")
    if name in builtin_names():
        raise ValidationError("bad_preset", "builtin episodes cannot be stored")
    episode_id = raw.get("episode")
    episode = EPISODES.get(episode_id) if isinstance(episode_id, str) else None
    if episode is None:
        raise ValidationError("bad_preset", "unknown episode")
    scale = raw.get("scale", episode["scale"])
    if scale not in SCALES:
        raise ValidationError("bad_preset", "unknown scale")
    root = raw.get("root", episode["root"])
    if root not in ROOT_NOTES:
        raise ValidationError("bad_preset", "unknown root")
    mix_in = raw.get("mix", episode["mix"])
    if not isinstance(mix_in, dict):
        raise ValidationError("bad_preset", "mix must be an object")
    mix = {key: _unit(mix_in.get(key, episode["mix"][key]), key) for key in _MIX_KEYS}
    return {
        "name": name,
        "episode": episode_id,
        "scale": scale,
        "root": root,
        "octave": _bounded_int(raw.get("octave", episode["octave"]), 1, 7, "octave"),
        "tempo": _bounded_int(raw.get("tempo", episode["tempo"]), 40, 200, "tempo"),
        "mix": mix,
        "reactivity": _unit(raw.get("reactivity", episode["reactivity"]), "reactivity"),
    }


def episode_rows() -> list[dict]:
    rows = []
    for episode in EPISODES.values():
        rows.append(
            {
                "id": episode["id"],
                "name": episode["name"],
                "scale": episode["scale"],
                "root": episode["root"],
                "octave": episode["octave"],
                "tempo": episode["tempo"],
                "mix": dict(episode["mix"]),
                "reactivity": episode["reactivity"],
                "builtin": True,
            }
        )
    return rows


def preset_count(store: Store) -> int:
    return len(store.read_presets())


def list_presets(store: Store) -> dict:
    return {"presets": store.read_presets(), "episodes": episode_rows()}


def save_preset(store: Store, preset: dict, *, now: datetime) -> dict:
    del now
    clean = normalize_preset(preset)
    current = store.read_presets()
    replaced = False
    updated = []
    for row in current:
        if row.get("name") == clean["name"]:
            updated.append(clean)
            replaced = True
        else:
            updated.append(row)
    if not replaced:
        if len(updated) >= _PRESET_CAP:
            raise ValidationError("bad_preset", "preset cap is 100")
        updated.append(clean)
    store.write_presets(updated)
    return {"preset": clean}


def delete_preset(store: Store, name: str, *, now: datetime) -> dict:
    del now
    if not isinstance(name, str) or name == "":
        raise ValidationError("bad_preset", "preset name is required")
    if name in builtin_names():
        raise ValidationError("bad_preset", "builtin episodes cannot be deleted")
    current = store.read_presets()
    updated = [row for row in current if row.get("name") != name]
    if len(updated) == len(current):
        raise NotFound("not_found", f"unknown preset {name!r}")
    store.write_presets(updated)
    return {"deleted": name}
