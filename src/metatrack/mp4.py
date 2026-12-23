"""Wave G extension: on-demand MP4 export (spec/06-recording/mp4-export.md).

Pure-Python stdlib PPM frame renderer (1280x720) with a built-in 5x7 ASCII
bitmap font, plus an optional `ffmpeg` subprocess pipeline. Zero Python
runtime dependencies.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from metatrack import model, recording
from metatrack.errors import InvalidTransition, NotFound, ValidationError
from metatrack.store import Store

WIDTH = 1280
HEIGHT = 720
SOURCES = ("auto", "shots", "states")

BG_RGB = (11, 16, 32)  # #0b1020
HEADER_RGB = (19, 27, 51)  # #131b33
BORDER_RGB = (36, 50, 88)  # #243258
ROW_ALT_RGB = (15, 23, 42)  # #0f172a
TRACK_RGB = (30, 41, 59)  # #1e293b
INK_RGB = (241, 245, 249)  # #f1f5f9
TEXT_RGB = (226, 232, 240)  # #e2e8f0
SUB_RGB = (203, 213, 225)  # #cbd5e1
MUTED_RGB = (148, 163, 184)  # #94a3b8
ACCENT_RGB = (56, 189, 248)  # #38bdf8
DARK_INK_RGB = (11, 16, 32)

STATE_COLORS: dict[str, tuple[int, int, int]] = {
    "done": (34, 197, 94),
    "running": (56, 189, 248),
    "blocked": (245, 158, 11),
    "failed": (239, 68, 68),
    "queued": (100, 116, 139),
}

# 5x7 bitmap font for printable ASCII 32..126. Each row is a 5-bit mask (MSB left).
_FONT_5X7: dict[str, tuple[int, int, int, int, int, int, int]] = {
    " ": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00),
    "!": (0x04, 0x04, 0x04, 0x04, 0x04, 0x00, 0x04),
    '"': (0x0A, 0x0A, 0x0A, 0x00, 0x00, 0x00, 0x00),
    "#": (0x0A, 0x0A, 0x1F, 0x0A, 0x1F, 0x0A, 0x0A),
    "$": (0x04, 0x0F, 0x14, 0x0E, 0x05, 0x1E, 0x04),
    "%": (0x18, 0x19, 0x02, 0x04, 0x08, 0x13, 0x03),
    "&": (0x0C, 0x12, 0x14, 0x08, 0x15, 0x12, 0x0D),
    "'": (0x0C, 0x04, 0x08, 0x00, 0x00, 0x00, 0x00),
    "(": (0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02),
    ")": (0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08),
    "*": (0x00, 0x04, 0x15, 0x0E, 0x15, 0x04, 0x00),
    "+": (0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00),
    ",": (0x00, 0x00, 0x00, 0x00, 0x0C, 0x04, 0x08),
    "-": (0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00),
    ".": (0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C),
    "/": (0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x00),
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E),
    "1": (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "2": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F),
    "3": (0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E),
    "4": (0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02),
    "5": (0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E),
    "6": (0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E),
    "7": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08),
    "8": (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E),
    "9": (0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
    ":": (0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x0C, 0x00),
    ";": (0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x04, 0x08),
    "<": (0x02, 0x04, 0x08, 0x10, 0x08, 0x04, 0x02),
    "=": (0x00, 0x00, 0x1F, 0x00, 0x1F, 0x00, 0x00),
    ">": (0x08, 0x04, 0x02, 0x01, 0x02, 0x04, 0x08),
    "?": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x00, 0x04),
    "@": (0x0E, 0x11, 0x01, 0x0D, 0x15, 0x15, 0x0E),
    "A": (0x0E, 0x11, 0x11, 0x11, 0x1F, 0x11, 0x11),
    "B": (0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E),
    "C": (0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E),
    "D": (0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C),
    "E": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F),
    "F": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10),
    "G": (0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F),
    "H": (0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "I": (0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "J": (0x07, 0x02, 0x02, 0x02, 0x02, 0x12, 0x0C),
    "K": (0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11),
    "L": (0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F),
    "M": (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    "N": (0x11, 0x11, 0x19, 0x15, 0x13, 0x11, 0x11),
    "O": (0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "P": (0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10),
    "Q": (0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D),
    "R": (0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11),
    "S": (0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E),
    "T": (0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "U": (0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "V": (0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04),
    "W": (0x11, 0x11, 0x11, 0x15, 0x15, 0x15, 0x0A),
    "X": (0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11),
    "Y": (0x11, 0x11, 0x11, 0x0A, 0x04, 0x04, 0x04),
    "Z": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F),
    "[": (0x0E, 0x08, 0x08, 0x08, 0x08, 0x08, 0x0E),
    "\\": (0x00, 0x10, 0x08, 0x04, 0x02, 0x01, 0x00),
    "]": (0x0E, 0x02, 0x02, 0x02, 0x02, 0x02, 0x0E),
    "^": (0x04, 0x0A, 0x11, 0x00, 0x00, 0x00, 0x00),
    "_": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1F),
    "`": (0x08, 0x04, 0x02, 0x00, 0x00, 0x00, 0x00),
    "a": (0x00, 0x00, 0x0E, 0x01, 0x0F, 0x11, 0x0F),
    "b": (0x10, 0x10, 0x16, 0x19, 0x11, 0x11, 0x1E),
    "c": (0x00, 0x00, 0x0E, 0x10, 0x10, 0x11, 0x0E),
    "d": (0x01, 0x01, 0x0D, 0x13, 0x11, 0x11, 0x0F),
    "e": (0x00, 0x00, 0x0E, 0x11, 0x1F, 0x10, 0x0E),
    "f": (0x06, 0x09, 0x08, 0x1C, 0x08, 0x08, 0x08),
    "g": (0x00, 0x0F, 0x11, 0x11, 0x0F, 0x01, 0x0E),
    "h": (0x10, 0x10, 0x16, 0x19, 0x11, 0x11, 0x11),
    "i": (0x04, 0x00, 0x0C, 0x04, 0x04, 0x04, 0x0E),
    "j": (0x02, 0x00, 0x06, 0x02, 0x02, 0x12, 0x0C),
    "k": (0x10, 0x10, 0x12, 0x14, 0x18, 0x14, 0x12),
    "l": (0x0C, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "m": (0x00, 0x00, 0x1A, 0x15, 0x15, 0x11, 0x11),
    "n": (0x00, 0x00, 0x16, 0x19, 0x11, 0x11, 0x11),
    "o": (0x00, 0x00, 0x0E, 0x11, 0x11, 0x11, 0x0E),
    "p": (0x00, 0x00, 0x1E, 0x11, 0x1E, 0x10, 0x10),
    "q": (0x00, 0x00, 0x0D, 0x13, 0x0F, 0x01, 0x01),
    "r": (0x00, 0x00, 0x16, 0x19, 0x10, 0x10, 0x10),
    "s": (0x00, 0x00, 0x0E, 0x10, 0x0E, 0x01, 0x1E),
    "t": (0x08, 0x08, 0x1C, 0x08, 0x08, 0x09, 0x06),
    "u": (0x00, 0x00, 0x11, 0x11, 0x11, 0x13, 0x0D),
    "v": (0x00, 0x00, 0x11, 0x11, 0x11, 0x0A, 0x04),
    "w": (0x00, 0x00, 0x11, 0x11, 0x15, 0x15, 0x0A),
    "x": (0x00, 0x00, 0x11, 0x0A, 0x04, 0x0A, 0x11),
    "y": (0x00, 0x00, 0x11, 0x11, 0x0F, 0x01, 0x0E),
    "z": (0x00, 0x00, 0x1F, 0x02, 0x04, 0x08, 0x1F),
    "{": (0x02, 0x04, 0x04, 0x08, 0x04, 0x04, 0x02),
    "|": (0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "}": (0x08, 0x04, 0x04, 0x02, 0x04, 0x04, 0x08),
    "~": (0x00, 0x00, 0x08, 0x15, 0x02, 0x00, 0x00),
}
_FALLBACK_GLYPH = _FONT_5X7["?"]


def sanitize_ascii(text: object) -> str:
    """Replace non-printable or non-ASCII characters with '?'."""
    if text is None:
        return ""
    raw = str(text)
    return "".join(ch if 32 <= ord(ch) <= 126 else "?" for ch in raw)


class _Canvas:
    def __init__(self, width: int = WIDTH, height: int = HEIGHT, bg: tuple[int, int, int] = BG_RGB) -> None:
        self.width = width
        self.height = height
        self.stride = width * 3
        self.buf = bytearray(bytes(bg) * (width * height))

    def fill_rect(self, x: int, y: int, w: int, h: int, rgb: tuple[int, int, int]) -> None:
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.width, x + w)
        y1 = min(self.height, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        row_bytes = bytes(rgb) * (x1 - x0)
        start = x0 * 3
        end = x1 * 3
        stride = self.stride
        buf = self.buf
        for yy in range(y0, y1):
            base = yy * stride
            buf[base + start : base + end] = row_bytes

    def draw_text(
        self,
        x: int,
        y: int,
        text: object,
        rgb: tuple[int, int, int],
        *,
        scale: int = 2,
        max_chars: int | None = None,
    ) -> None:
        s = sanitize_ascii(text)
        if max_chars is not None and len(s) > max_chars:
            s = (s[: max_chars - 3] + "...") if max_chars >= 4 else s[:max_chars]
        px_run = bytes(rgb) * scale
        run_len = len(px_run)
        adv = 6 * scale
        stride = self.stride
        width = self.width
        height = self.height
        buf = self.buf
        cur_x = x
        for ch in s:
            if cur_x >= width:
                break
            glyph = _FONT_5X7.get(ch, _FALLBACK_GLYPH)
            for row_idx, mask in enumerate(glyph):
                if not mask:
                    continue
                yy_base = y + row_idx * scale
                for col in range(5):
                    if not (mask & (1 << (4 - col))):
                        continue
                    px = cur_x + col * scale
                    if px < 0 or px + scale > width:
                        continue
                    off_x = px * 3
                    for sy in range(scale):
                        yy = yy_base + sy
                        if 0 <= yy < height:
                            pos = yy * stride + off_x
                            buf[pos : pos + run_len] = px_run
            cur_x += adv

    def to_ppm(self) -> bytes:
        header = f"P6\n{self.width} {self.height}\n255\n".encode("ascii")
        return header + bytes(self.buf)


def render_state_frame(meta: dict, frame: dict) -> bytes:
    """Render one `states.jsonl` entry into a 1280x720 binary PPM (P6) image."""
    snap = frame.get("snapshot") if isinstance(frame.get("snapshot"), dict) else {}
    cv = _Canvas()

    # Header bar
    cv.fill_rect(0, 0, WIDTH, 88, HEADER_RGB)
    cv.fill_rect(0, 88, WIDTH, 2, BORDER_RGB)

    project = snap.get("project") or meta.get("label") or meta.get("id") or "meta-track"
    rec_id = meta.get("id") or ""
    ts = frame.get("t") or snap.get("serverTime") or ""
    cv.draw_text(20, 14, project, INK_RGB, scale=2, max_chars=28)
    cv.draw_text(380, 14, rec_id, MUTED_RGB, scale=2, max_chars=28)
    cv.draw_text(WIDTH - 20 - min(len(sanitize_ascii(ts)), 24) * 12, 14, ts, ACCENT_RGB, scale=2, max_chars=24)

    counts = snap.get("counts") if isinstance(snap.get("counts"), dict) else {}
    totals = ((snap.get("tokenSummary") or {}).get("totals") or {}) if isinstance(snap.get("tokenSummary"), dict) else {}
    tok_total = int(totals.get("total") or 0)
    est_usd = float(totals.get("estCostUsd") or 0.0)
    progress = float(snap.get("progress") or 0.0)
    summary = (
        f"run:{int(counts.get('running') or 0)} "
        f"blk:{int(counts.get('blocked') or 0)} "
        f"fail:{int(counts.get('failed') or 0)} "
        f"done:{int(counts.get('done') or 0)}  "
        f"tok:{tok_total}  ${est_usd:.2f}  {progress:.0f}%"
    )
    cv.draw_text(20, 50, summary, SUB_RGB, scale=2, max_chars=96)

    # Agent / phase rows (up to 16 visible)
    agents = [a for a in (snap.get("agents") or []) if isinstance(a, dict)]
    if not agents:
        cv.draw_text(20, 120, "(no agents)", MUTED_RGB, scale=2)
    else:
        for idx, agent in enumerate(agents[:16]):
            ry = 102 + idx * 32
            if idx % 2 == 0:
                cv.fill_rect(0, ry, WIDTH, 32, ROW_ALT_RGB)
            aid = agent.get("id") or ""
            phase = agent.get("phase") or "-"
            state = str(agent.get("state") or "queued")
            try:
                pct = max(0, min(100, int(agent.get("pct") or 0)))
            except (TypeError, ValueError):
                pct = 0
            msg = agent.get("lastMsg") or ""

            cv.draw_text(20, ry + 9, aid, TEXT_RGB, scale=2, max_chars=16)
            cv.draw_text(220, ry + 9, phase, MUTED_RGB, scale=2, max_chars=10)

            badge_rgb = STATE_COLORS.get(state, STATE_COLORS["queued"])
            cv.fill_rect(355, ry + 5, 96, 22, badge_rgb)
            cv.draw_text(363, ry + 9, state, DARK_INK_RGB, scale=2, max_chars=7)

            cv.fill_rect(468, ry + 9, 140, 14, TRACK_RGB)
            fill_w = int(140 * pct / 100)
            if fill_w > 0:
                cv.fill_rect(468, ry + 9, fill_w, 14, badge_rgb)
            cv.draw_text(618, ry + 9, f"{pct:3d}%", SUB_RGB, scale=2, max_chars=4)
            cv.draw_text(678, ry + 9, msg, SUB_RGB, scale=2, max_chars=48)

    # Checks footer
    cv.fill_rect(0, 624, WIDTH, 2, BORDER_RGB)
    cv.fill_rect(0, 626, WIDTH, HEIGHT - 626, HEADER_RGB)

    checks = [c for c in (snap.get("checks") or []) if isinstance(c, dict)]
    c_counts = {"pass": 0, "fail": 0, "running": 0, "skip": 0}
    for chk in checks:
        st = str(chk.get("status") or "")
        if st in c_counts:
            c_counts[st] += 1
    cv.draw_text(
        20,
        640,
        f"CHECKS  pass:{c_counts['pass']}  fail:{c_counts['fail']}  "
        f"running:{c_counts['running']}  skip:{c_counts['skip']}",
        INK_RGB,
        scale=2,
        max_chars=96,
    )
    if checks:
        recent = "  ".join(f"{c.get('name') or '?'}:{c.get('status') or '?'}" for c in checks[-8:])
    else:
        recent = "none"
    cv.draw_text(20, 676, recent, MUTED_RGB, scale=2, max_chars=100)

    return cv.to_ppm()


def render_title_frame(meta: dict) -> bytes:
    """Render a 1280x720 binary PPM (P6) title card for audio-only recordings."""
    cv = _Canvas()
    cv.fill_rect(138, 168, 1004, 384, BORDER_RGB)
    cv.fill_rect(140, 170, 1000, 380, HEADER_RGB)

    cv.draw_text(190, 215, "meta-track recording", ACCENT_RGB, scale=3, max_chars=48)
    cv.draw_text(190, 285, f"id: {meta.get('id') or ''}", INK_RGB, scale=2, max_chars=74)
    label = meta.get("label") or ""
    y = 325
    if label:
        cv.draw_text(190, y, f"label: {label}", SUB_RGB, scale=2, max_chars=74)
        y += 40
    cv.draw_text(190, y, f"started: {meta.get('startedAt') or '-'}", MUTED_RGB, scale=2, max_chars=74)
    y += 36
    cv.draw_text(190, y, f"stopped: {meta.get('stoppedAt') or '-'}", MUTED_RGB, scale=2, max_chars=74)
    y += 36
    reason = meta.get("stopReason") or "-"
    cv.draw_text(190, y, f"reason:  {reason}", MUTED_RGB, scale=2, max_chars=74)
    y += 44
    chunks = int(meta.get("audioChunks") or 0)
    abytes = int(meta.get("audioBytes") or 0)
    cv.draw_text(
        190,
        y,
        f"audio: {chunks} chunks ({recording._size(abytes)})",
        SUB_RGB,
        scale=2,
        max_chars=74,
    )
    return cv.to_ppm()


def _parse_ts(val: object) -> datetime | None:
    if not isinstance(val, str) or not val:
        return None
    try:
        return model.parse_time(val)
    except ValueError:
        return None


def compute_durations(
    source: str,
    meta: dict,
    frames: list[dict] | None = None,
    shot_count: int = 0,
) -> list[float]:
    """Compute per-frame durations in seconds according to the export spec."""
    cfg = meta.get("config") if isinstance(meta.get("config"), dict) else recording.DEFAULTS
    if source == "states":
        rows = list(frames or [])
        if not rows:
            return []
        default_every = float(cfg.get("stateEverySec", recording.DEFAULTS["stateEverySec"]))
        fallback = max(1.0, default_every)
        ts = [_parse_ts(f.get("t")) for f in rows]
        out: list[float] = []
        for i in range(len(rows) - 1):
            if ts[i] is not None and ts[i + 1] is not None:
                out.append(max(1.0, (ts[i + 1] - ts[i]).total_seconds()))
            else:
                out.append(fallback)
        stop_dt = _parse_ts(meta.get("stoppedAt"))
        if stop_dt is not None and ts[-1] is not None and stop_dt >= ts[-1]:
            out.append(max(1.0, (stop_dt - ts[-1]).total_seconds()))
        else:
            out.append(default_every)
        return out
    if source == "shots":
        if shot_count <= 0:
            return []
        start_dt = _parse_ts(meta.get("startedAt"))
        stop_dt = _parse_ts(meta.get("stoppedAt"))
        if start_dt is not None and stop_dt is not None:
            total = max(float(shot_count), (stop_dt - start_dt).total_seconds())
            per_shot = max(1.0, total / shot_count)
        else:
            per_shot = max(1.0, float(cfg.get("shotEverySec", recording.DEFAULTS["shotEverySec"])))
        return [per_shot] * shot_count
    if source == "title":
        start_dt = _parse_ts(meta.get("startedAt"))
        stop_dt = _parse_ts(meta.get("stoppedAt"))
        if start_dt is not None and stop_dt is not None:
            return [max(1.0, (stop_dt - start_dt).total_seconds())]
        return [1.0]
    raise ValidationError("bad_source", f"source must be auto, shots, or states; got {source!r}")


def _write_ffconcat(path: Path, names: list[str], durations: list[float]) -> None:
    lines = ["ffconcat version 1.0"]
    for name, dur in zip(names, durations):
        lines.append(f"file {name}")
        lines.append(f"duration {dur:.3f}")
    lines.append(f"file {names[-1]}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _place_atomic(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=".metatrack-mp4-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as dst, open(src, "rb") as inp:
            shutil.copyfileobj(inp, dst, length=65536)
        os.replace(tmp_path, dest)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def export_mp4(
    store: Store,
    rec_id: str,
    out_path: Path,
    *,
    source: str = "auto",
    force: bool = False,
    ffmpeg_bin: str | None = None,
) -> dict:
    """Export a stopped recording to an H.264/AAC MP4 file via ffmpeg."""
    meta = recording.get(store, rec_id)
    if meta.get("stoppedAt") is None:
        raise InvalidTransition("recording_active", "stop the recording before exporting it")
    if source not in SOURCES:
        raise ValidationError("bad_source", f"source must be auto, shots, or states; got {source!r}")

    out_path = Path(out_path)
    if out_path.exists() and out_path.is_dir():
        raise ValidationError("bad_path", f"output path is a directory: {out_path}")
    if out_path.parent.exists() and not out_path.parent.is_dir():
        raise ValidationError("bad_path", f"output parent is not a directory: {out_path.parent}")
    if out_path.exists() and not force:
        raise ValidationError("file_exists", f"output file already exists: {out_path}")

    shot_count = int(meta.get("shots") or 0)
    audio_count = int(meta.get("audioChunks") or 0)
    states = recording.read_states(store, meta["id"], limit=0)

    if source == "shots":
        if shot_count <= 0:
            raise NotFound("no_media", "recording has no shots")
        chosen = "shots"
    elif source == "states":
        if not states:
            raise NotFound("no_media", "recording has no state frames")
        chosen = "states"
    else:
        if shot_count > 0:
            chosen = "shots"
        elif states:
            chosen = "states"
        elif audio_count > 0:
            chosen = "title"
        else:
            raise ValidationError("empty_recording", "recording has no shots, state frames, or audio")

    ffmpeg = shutil.which("ffmpeg") if ffmpeg_bin is None else ffmpeg_bin
    if not ffmpeg:
        raise ValidationError("missing_ffmpeg", "ffmpeg is required on PATH to export MP4")

    durations = compute_durations(chosen, meta, frames=states, shot_count=shot_count)

    with tempfile.TemporaryDirectory(prefix="metatrack-mp4-") as tmp_str:
        tmpdir = Path(tmp_str)
        names: list[str] = []
        if chosen == "shots":
            for i in range(1, shot_count + 1):
                mime, src_path = recording.shot_path(store, meta["id"], i)
                ext = recording.SHOT_TYPES[mime]
                name = f"shot-{i:06d}.{ext}"
                shutil.copyfile(src_path, tmpdir / name)
                names.append(name)
        elif chosen == "states":
            for i, frame in enumerate(states, 1):
                name = f"frame-{i:06d}.ppm"
                (tmpdir / name).write_bytes(render_state_frame(meta, frame))
                names.append(name)
        else:
            name = "frame-000001.ppm"
            (tmpdir / name).write_bytes(render_title_frame(meta))
            names.append(name)

        _write_ffconcat(tmpdir / "frames.ffconcat", names, durations)

        has_audio = False
        audio_name: str | None = None
        if audio_count > 0:
            audio_mime, chunks = recording.audio_stream(store, meta["id"])
            audio_ext = recording.AUDIO_TYPES[audio_mime]
            audio_name = f"audio.{audio_ext}"
            with open(tmpdir / audio_name, "wb") as dst:
                for chunk in chunks:
                    try:
                        with open(chunk, "rb") as src:
                            shutil.copyfileobj(src, dst, length=65536)
                    except OSError:
                        raise NotFound("no_audio", "recording audio chunk is missing") from None
            has_audio = True

        argv = [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", "frames.ffconcat"]
        if has_audio and audio_name is not None:
            argv += ["-i", audio_name]
        argv += [
            "-vf",
            "scale=1280:720:force_original_aspect_ratio=decrease,"
            "pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=#0b1020,format=yuv420p",
            "-c:v",
            "libx264",
            "-r",
            "15",
        ]
        if has_audio:
            argv += ["-c:a", "aac", "-b:a", "128k", "-shortest"]
        argv += ["-movflags", "+faststart", "out.mp4"]

        try:
            proc = subprocess.run(
                argv,
                cwd=tmpdir,
                shell=False,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=300,
            )
        except subprocess.TimeoutExpired:
            raise ValidationError("export_failed", "ffmpeg timed out") from None
        except OSError as exc:
            raise ValidationError("export_failed", f"failed to execute ffmpeg: {exc}") from None

        if proc.returncode != 0:
            stderr_text = (proc.stderr or b"").decode("utf-8", errors="replace")
            tail = "\n".join(stderr_text.strip().splitlines()[-10:])
            raise ValidationError("export_failed", f"ffmpeg failed: {tail or f'exit {proc.returncode}'}")

        staged_out = tmpdir / "out.mp4"
        if not staged_out.is_file():
            raise ValidationError("export_failed", "ffmpeg did not create output file")

        _place_atomic(staged_out, out_path)

    return {
        "id": meta["id"],
        "path": str(out_path),
        "bytes": out_path.stat().st_size,
        "source": chosen,
        "frames": len(durations),
        "hasAudio": has_audio,
    }
