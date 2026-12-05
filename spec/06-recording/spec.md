# Wave G: studio recording

Waves A–F keep their signatures. This file adds recording to the sound studio. Recordings have three tracks:

- the studio's audio;
- tracker state sampled on a timer;
- optional page snapshots on a timer.

Every limit has a default and can be changed.

## Why

The Wave D table "Still out" dropped gantt's MP4 recorder because it needed Chrome and ffmpeg. This wave adds recording again without new binaries:

- The browser records audio with `MediaRecorder` from the studio's master bus.
- The "video" is not a video stream. It is a series of samples taken on a timer:
  - **State frames:** the snapshot, taken by the server every `stateEverySec` (default 60 s). They are enough to redraw the board at any moment.
  - **Shots:** optional page images that the browser takes every `shotEverySec` (default 60 s). It uses `getDisplayMedia`, so the user must agree in the browser.

No new runtime dependency is added. Only the web page opens an `AudioContext` or asks for screen capture. The CLI, TUI and GUI start and stop recordings, change the config, and list and delete recordings. Whatever surface starts it, a recording always keeps state frames. Audio and shots are added only while a dashboard tab is recording.

## Config: `.tracker/recording.json`

The file holds only changed keys. Missing keys take the default. If the file is invalid, the defaults are used and nothing is written.

| Key | Default | Bounds | Meaning |
|---|---|---|---|
| `maxDurationSec` | 86400 (24 h) | 60..604800 (7 d) | A recording stops at this age. |
| `maxBytes` | 536870912 (512 MiB) | 1 MiB..16 GiB | Bytes per recording, counting audio, shots and state. |
| `maxTotalBytes` | 4294967296 (4 GiB) | 1 MiB..256 GiB | Bytes for all recordings together. A new start is refused at or above this. |
| `audio` | true | bool | The page records audio. |
| `audioBitrate` | 32000 | 8000..256000 | Bits per second asked of `MediaRecorder`. 24 h at 32 kb/s is about 346 MB. |
| `chunkSec` | 10 | 1..60 | Seconds of audio per upload. |
| `states` | true | bool | Sample tracker state. |
| `stateEverySec` | 60 | 5..3600 | Seconds between state frames. |
| `shots` | false | bool | The page offers snapshots. |
| `shotEverySec` | 60 | 5..3600 | Seconds between shots. |
| `shotMaxWidth` | 1280 | 160..3840 | The page scales shots down to this width. |
| `shotQuality` | 0.6 | 0.1..0.95 | JPEG or WebP quality. |
| `shotMaxBytes` | 1048576 (1 MiB) | 16 KiB..8 MiB | Largest accepted shot. |

Validation rules:

- Integers must be `int` and not `bool`.
- `shotQuality` may be an int or a float.
- Booleans must be `bool`.
- An unknown key or an out-of-bounds value raises `ValidationError("bad_config")`, and nothing is written.
- `set_config` merges a partial change over the current config. `reset=True` deletes the file first.

## Layout: `.tracker/recordings/<id>/`

- **`id`** is `rec-YYYYMMDD-HHMMSS` in UTC, from `now`. On a collision it gets `-2`, `-3` and so on. It must match `ID_RE`.
- **`meta.json`** holds the recording's state, as shown below.
- **`audio/000001.<ext>`** and later files are audio chunks numbered from 1. `ext` comes from the first chunk's MIME type: `webm`, `ogg` or `m4a`. Joined in order they form one playable stream.
- **`shots/000001.<ext>`** and later files are shots. `ext` is `jpg`, `png` or `webp`.
- **`states.jsonl`** has one line per state frame: `{"t":..., "hash":..., "snapshot":{...}}`. The snapshot is stored without `root`.

Example `meta.json`:

```json
{
  "id": "rec-20261205-104600",
  "label": "",
  "startedAt": "2026-12-05T10:46:00.000Z",
  "stoppedAt": null,
  "stopReason": null,
  "config": { "...": "config at start" },
  "bytes": 0,
  "audioChunks": 0,
  "audioMime": null,
  "audioBytes": 0,
  "shots": 0,
  "shotBytes": 0,
  "states": 0,
  "stateBytes": 0,
  "lastStateAt": null,
  "lastShotAt": null,
  "lastAudioAt": null
}
```

`stopReason` is one of:

- `user`
- `max_duration`
- `max_bytes`
- `max_total`

A recording uses the config it was started with. A config change applies to the next recording.

## Rules

- At most one recording is active at a time. Starting a second raises `InvalidTransition("recording_active")`, which HTTP returns as 409.
- `start` refuses with `ValidationError("quota_full")` when the bytes already used are at or above `maxTotalBytes`.
- `label` is optional, up to 80 printable characters. Anything else is `bad_label`.
- Any append to a recording that is not active raises `InvalidTransition("not_recording")`.
- An unknown id raises `NotFound("unknown_recording")`.
- Every append first checks the time. If `now - startedAt >= maxDurationSec`, the recording stops with `max_duration`, nothing is written, and the result is `{"stopped": true, ...}`.
- If an append would push `bytes` past `maxBytes`, the recording stops with `max_bytes` and nothing is written. If it would push the total for all recordings past `maxTotalBytes`, it stops with `max_total`. **Once the limit is reached, nothing more is written.**
- **Audio chunk** limits:
  - It must be 1 byte to 4 MiB (`AUDIO_CHUNK_MAX`). Otherwise it is `body_too_large` or `empty_chunk`.
  - Its MIME type, with any `;codecs=` parameters removed, must be `audio/webm`, `audio/ogg` or `audio/mp4`. Otherwise it is `bad_media`.
  - Every chunk must have the same MIME type as the first. A different type is `bad_media`.
  - The first chunk must begin with the container's magic bytes:
    - EBML `1A45DFA3` for webm;
    - `OggS` for ogg;
    - `ftyp` at offset 4 for mp4.
- **Shot** limits:
  - The MIME type is `image/jpeg`, `image/png` or `image/webp`.
  - The magic bytes must match the type.
  - It may be at most `shotMaxBytes`. Larger is `body_too_large`.
  - A shot within `shotEverySec / 2` of the last one is `too_soon`. A page cannot flood the disk.
- **State frames** are written by `tick` only when `states` is on and at least `stateEverySec` has passed since `lastStateAt`, or when none has been written yet.
- `tick(store, now=, snapshot_fn=)` handles the active recording, if there is one. It first stops the recording for `max_duration` when that applies, then writes a state frame when one is due. It returns the meta, or `None`. Several callers are safe, because the meta read-modify-write runs under the store lock. Callers are the `serve` loop, the TUI and GUI refresh, and `meta-track record tick`.
- `delete` on an active recording raises `recording_active`. Stop it first.
- Recording files are served only through `audio_stream` and `shot_path`. Both validate the id and index and never join a request path.

## Snapshot

`snapshot["studio"]["recording"] = {"active": <id or null>, "count": <n>}`. It changes only on start, stop and delete, not on each chunk. Byte counts change too often to include, and the hash would change every few seconds.

## Commands (`metatrack.recording`, re-exported through `commands`)

```python
DEFAULTS: dict; BOUNDS: dict
AUDIO_CHUNK_MAX = 4 * 1024 * 1024
def default_config() -> dict
def validate_config(raw: dict, base: dict | None = None) -> dict
def read_config(store) -> dict
def set_config(store, changes: dict, *, reset: bool = False, now) -> dict          # {config}
def start(store, *, label: str = "", now) -> dict                                  # {recording}
def stop(store, rec_id: str | None = None, *, reason: str = "user", now) -> dict   # {recording}
def active(store) -> dict | None
def get(store, rec_id) -> dict
def list_recordings(store) -> dict             # {recordings (newest first), totalBytes, active, config}
def delete(store, rec_id, *, now) -> dict      # {deleted}
def append_audio(store, rec_id, data: bytes, mime: str, *, now) -> dict   # {recording, stopped}
def append_shot(store, rec_id, data: bytes, mime: str, *, now) -> dict    # {recording, stopped}
def append_state(store, rec_id, snapshot: dict, *, now) -> dict           # {recording, stopped}
def tick(store, *, now, snapshot_fn) -> dict | None
def audio_stream(store, rec_id) -> tuple[str, list[Path]]   # (mime, chunk paths in order)
def shot_path(store, rec_id, n: int) -> tuple[str, Path]
def read_states(store, rec_id, *, limit: int = 2000) -> list[dict]
def status_line(meta: dict | None, *, now) -> str   # "rec rec-... 01:02:03 12.3 MiB of 512 MiB, stops at 24h" | "not recording"
```

## Surfaces

| Surface | Commands |
|---|---|
| CLI | `meta-track record start [--label L]`, `record stop`, `record status`, `record tick`, `record config [--max-hours H] [--max-mb N] [--total-gb N] [--audio on\|off] [--bitrate N] [--chunk-sec N] [--states on\|off] [--state-every N] [--shots on\|off] [--shot-every N] [--shot-width N] [--shot-quality Q] [--shot-max-kb N] [--reset]`, `recordings`, `recordings rm ID` |
| HTTP | `GET /api/recordings`, `GET /api/recordings/config`, `POST /api/recordings/config`, `POST /api/recordings/start`, `POST /api/recordings/stop`, `POST /api/recordings/delete {id}`, `POST /api/recordings/<id>/audio` (raw body), `POST /api/recordings/<id>/shot` (raw body), `GET /api/recordings/<id>`, `GET /api/recordings/<id>/audio`, `GET /api/recordings/<id>/shots/<n>`, `GET /api/recordings/<id>/states` |
| Web | The Studio panel has a Record button, elapsed time and size, a "with snapshots" checkbox, a recordings list with audio playback, a shot strip and delete, and a config form. |
| TUI | Key `R` starts or stops a recording. The studio panel shows `status_line`. |
| GUI | A "record" button starts or stops a recording. The studio dialog shows `status_line`. |

HTTP routes:

- All POSTs go through the same-origin guard.
- Raw-body routes read at most `AUDIO_CHUNK_MAX` or `shotMaxBytes` (body larger → 413 `body_too_large` without reading it).
- The JSON routes keep the 64 KiB cap.
- `serve` runs `tick` every second when a recording is active, and the loop checks for one every 5 s when none is.

## Tests

| ID | What |
|---|---|
| TC-REC01 | Defaults match the table. Each bound accepts its edges and rejects edge ± 1. Unknown keys and bool-as-int are rejected. |
| TC-REC02 | Start, then stop. The meta and the snapshot `studio.recording` both change. A second start gives `recording_active`. |
| TC-REC03 | After `maxDurationSec` an append stops the recording with `max_duration` and writes nothing. `tick` does the same. |
| TC-REC04 | `maxBytes` gives `max_bytes` and the file count does not grow. `maxTotalBytes` across two recordings gives `max_total`. A start at the quota gives `quota_full`. |
| TC-REC05 | Bad MIME type, bad magic bytes, a MIME change between chunks, an empty chunk and an oversize chunk are rejected. |
| TC-REC06 | A shot within half the interval gives `too_soon`. |
| TC-REC07 | `tick` writes state frames every `stateEverySec`, and none while `states` is false. |
| TC-REC08 | HTTP upload over the cap gives 413 without reading the body. A cross-origin POST gives 403. An id with `..` gives 404. |
| TC-REC09 | The `audio_stream` concatenation equals the uploaded bytes in order. |
| TC-REC10 | CLI and HTTP `config` give the same file. CLI `record start` and HTTP `start` give the same snapshot hash. |
| TC-REC11 | A simulated 24 h at 60 s intervals writes 1,440 state frames, within budget, in less than 5 s. |

## Order

1. Write `recording.py` and the store methods (the contract). Then, in parallel: core tests, HTTP, web UI, CLI/TUI/GUI, and docs.
2. Run `scripts/verify.sh`.
