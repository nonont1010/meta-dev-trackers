# Wave G Extension: MP4 Export

Adds on-demand `.mp4` export for stopped Wave G recordings via an optional `ffmpeg` binary on `PATH`, preserving zero Python runtime dependencies.

## Design Goals

- **Zero Python dependencies:** Pure-Python stdlib RGB PPM frame renderer (`1280x720`) with a built-in 5x7 ASCII bitmap font; no Pillow, Cairo, Playwright, or `libfreetype` dependency.
- **Every stopped recording is exportable:** Uses captured browser screenshots (`shots/*`) when present; falls back to rendering `states.jsonl` snapshots into board frames; falls back to a single `meta.json` title card when only `audio/*` exists.
- **Non-destructive & quota-neutral:** Default CLI output writes outside `.tracker/` (`./<id>.mp4`); HTTP `GET /api/recordings/<id>/mp4` builds in a `TemporaryDirectory`, streams `video/mp4`, and cleans up immediately.

## Source Selection & Timing

`source` is one of `"auto"` (default), `"shots"`, or `"states"`:

1. `auto`:
   - If `meta["shots"] > 0`, use `shots/*` in order (`source = "shots"`).
   - Else if `states.jsonl` has at least 1 valid frame, render state frames (`source = "states"`).
   - Else if `meta["audioChunks"] > 0`, render 1 title card from `meta.json` (`source = "title"`).
   - Else raise `ValidationError("empty_recording", ...)`.
2. `shots`: require `meta["shots"] > 0`, else raise `NotFound("no_media", ...)`.
3. `states`: require at least 1 valid frame in `states.jsonl`, else raise `NotFound("no_media", ...)`.
4. Any other `source` raises `ValidationError("bad_source", ...)`.

Active recordings (`meta["stoppedAt"] is None`) raise `InvalidTransition("recording_active", ...)` so chunk writes cannot race with export.

### Frame Durations

- **`states`:** Consecutive frame duration is `max(1.0, (t[i+1] - t[i]).total_seconds())`. The final frame duration is `max(1.0, (stoppedAt - t[-1]).total_seconds())` if `stoppedAt` >= `t[-1]`, else `float(config["stateEverySec"])`.
- **`shots`:** Total duration is `max(float(len(shots)), (stoppedAt - startedAt).total_seconds())` when timestamps parse cleanly, divided evenly across shots (minimum `1.0` s per shot); fallback is `float(config["shotEverySec"])` per shot.
- **`title` (audio-only):** Total duration from `(stoppedAt - startedAt).total_seconds()` clamped to `>= 1.0`, or `1.0` s if timestamps cannot be parsed (`ffmpeg` `-shortest` aligns with audio).

## Pure-Python PPM Frame Renderer (`src/metatrack/mp4.py`)

- Outputs binary PPM (`P6`, `1280x720`, 24-bit RGB) to temporary files `frame-000001.ppm`, ...
- Renders high-contrast dark background (`#0b1020`) with:
  - Header bar: project name, recording id, frame timestamp `t` (UTC), summary counts (`running`, `blocked`, `failed`, total tokens & est USD).
  - Phase/agent rows (up to 16 visible rows): agent id, phase, status badge, 0–100% progress bar, truncated last message.
  - Checks footer: pass/fail/running counts and recent check names.
- All text is sanitized to printable ASCII (unknown glyphs mapped to `?`) before 5x7 glyph lookup.

## `ffmpeg` Pipeline

- Locate binary via `ffmpeg_bin or shutil.which("ffmpeg")`; if missing, raise `ValidationError("missing_ffmpeg", "ffmpeg is required on PATH to export MP4")`.
- Concat file (`frames.ffconcat`): `ffconcat version 1.0` run with `cwd=tmpdir` referencing staged/relative filenames (`frame-000001.ppm` or `shot-000001.<ext>`), `duration <sec>` for each frame, plus a trailing `file <last_frame>` (required by `ffmpeg` concat demuxer so the last frame holds its duration). Staging relative names in `tmpdir` avoids path-quoting bugs if the workspace path contains spaces or quotes.
- Audio input (when `audioChunks > 0`): concatenate ordered `audio_stream(store, rec_id)` files into `<tmpdir>/audio.<ext>` so `ffmpeg` sees one valid container stream.
- `subprocess.run(argv, cwd=tmpdir, shell=False, capture_output=True, timeout=300)` with:
  - `-y -f concat -safe 0 -i frames.ffconcat`
  - (if audio) `-i audio.<ext>`
  - `-vf scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=#0b1020,format=yuv420p -c:v libx264 -r 15`
  - (if audio) `-c:a aac -b:a 128k -shortest`
  - `-movflags +faststart out.mp4`
- Non-zero return code or timeout raises `TrackerError` (`ValidationError("export_failed", ...)` with stderr tail).

## Core API (`metatrack.mp4` + `commands.py`)

```python
def export_mp4(
    store: Store,
    rec_id: str,
    out_path: Path,
    *,
    source: str = "auto",
    force: bool = False,
    ffmpeg_bin: str | None = None,
) -> dict:
    # Returns {"id": rec_id, "path": str(out_path), "bytes": int, "source": str, "frames": int, "hasAudio": bool}
```

- `out_path` must not be an existing directory (`ValidationError("bad_path", ...)`) and must not be an existing file unless `force=True` (else `ValidationError("file_exists", ...)`).
- Encode into `<tmpdir>/out.mp4` first, then move/copy to `out_path` after `ffmpeg` succeeds so failed runs leave no corrupt `.mp4`.
- `commands.record_export(store, rec_id, out_path=None, *, source="auto", force=False) -> dict` defaults `out_path` to `Path.cwd() / f"{rec_id}.mp4"`.

## Surfaces

- **CLI (`src/metatrack/cli.py`):**
  - `meta-track record export ID [--out PATH] [--source auto|shots|states] [--force]`
  - Text output: `<path> (<bytes>, <source>, <frames> frames)` (plus `, audio` when `hasAudio` is true).
  - `--json` output: `{id, path, bytes, source, frames, hasAudio}`.
  - Client mode (`--url`): downloads `GET /api/recordings/<id>/mp4?source=...` to `--out` (default `./<id>.mp4`), respecting `--force`.
- **HTTP (`src/metatrack/web.py`):**
  - `GET /api/recordings/<id>/mp4` (query `?source=auto|shots|states`, default `auto`).
  - `_REC_GET_RE` extended to accept `mp4` alongside `audio|states|shots/<n>`.
  - Validates `rec_id` (`_require_id` -> 404 on bad id / `..`), runs `export_mp4` into a `TemporaryDirectory`, sends `200` with `Content-Type: video/mp4`, `Content-Length`, and `Content-Disposition: attachment; filename="<rec_id>.mp4"`.
- **Web UI (`src/metatrack/resources/index.html`):**
  - Add an **Export MP4** link/button on each stopped recording row in the Studio recordings list pointing to `/api/recordings/<id>/mp4` with `download="<id>.mp4"`.

## Error Codes

| Code | HTTP | Condition |
|---|---|---|
| `unknown_recording` | 404 | Invalid or missing recording id |
| `recording_active` | 409 | Recording has not stopped yet |
| `bad_source` | 400 | `source` not in `auto`, `shots`, `states` |
| `no_media` | 404 | Forced `shots` or `states` has 0 frames |
| `empty_recording` | 400 | `auto` finds 0 shots, 0 state frames, and 0 audio chunks |
| `missing_ffmpeg` | 400 | `ffmpeg` binary not found on `PATH` |
| `file_exists` | 400 | Target `--out` exists and `--force` is not set |
| `bad_path` | 400 | Target `--out` points to a directory |
| `export_failed` | 400 | `ffmpeg` exited non-zero or timed out |

## Tests

- **Unit (`tests/unit/test_recording_export.py`):**
  - PPM renderer produces valid `P6 1280 720 255` headers and deterministic pixel output for sample snapshots, including non-ASCII sanitization.
  - Source selection (`auto` prefers `shots` over `states`, falls back to `states`, falls back to `title` for audio-only, rejects empty).
  - Duration calculations for `states`, `shots`, and `title`.
  - Error paths: `unknown_recording`, `recording_active`, `bad_source`, `no_media`, `empty_recording`, `missing_ffmpeg`, `file_exists`, `export_failed` (mocked `subprocess.run`).
- **Integration (`tests/integration/test_recording_export_ffmpeg.py`):**
  - Real `ffmpeg` export from `states.jsonl`, from `shots/`, and with `audio` chunks; verify `ftyp` MP4 box and `ffprobe` video/audio streams.
  - HTTP `GET /api/recordings/<id>/mp4` returns `200 video/mp4` for valid stopped recording, `404` for `..`/unknown id, `409` for active recording.
  - CLI `meta-track record export <id> --out ... --json` end-to-end.
