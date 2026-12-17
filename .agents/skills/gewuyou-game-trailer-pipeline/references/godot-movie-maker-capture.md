# Godot 4 Offscreen Movie Maker Capture Guide

Production-verified patterns and pitfall preventions for capturing frame-exact lossless video + pure SFX offscreen in Godot 4 (.NET / GDScript) under Linux `xvfb-run`.

## 1. Native Resolution Override (`override.cfg`)

- **Pitfall**: When `project.godot` defines `window/size/window_width_override` or `window_height_override` (e.g., `1440x810`), Godot 4's `--write-movie` ignores CLI `--resolution 1920x1080` and `-f`, silently recording at the smaller override size.
- **Fix**: Wrap capture in a context manager that writes a temporary `<game_dir>/override.cfg`:
  ```ini
  [display]
  window/size/window_width_override=1920
  window/size/window_height_override=1080
  ```
  Always restore the prior file or unlink it in `finally`. Also assert Godot's stdout log matches `recording movie in <W>×<H>` (or `<W>x<H>`) after each shot so silent resolution regressions fail immediately.

## 2. Pure 48 kHz Offscreen SFX Without PulseAudio

- **Pitfall**: Passing `--audio-driver Dummy` (standard for smoke tests) or calling smoke-mode audio muting produces silent `frame.wav` tracks. Conversely, leaving in-game BGM unmuted causes abrupt music jumps at every cut.
- **Fix**:
  1. Launch under `xvfb-run -a -s "-screen 0 1920x1080x24 -nolisten tcp"` with `PULSE_SERVER=unix:<tmp>/no-pulse` and **omit** `--audio-driver Dummy`. Godot's software mixer still renders full 48 kHz stereo PCM into Movie Maker's `frame.wav`.
  2. In trailer mode, skip smoke audio muting; unmute `Master`, `SFX`, and `UI` buses, and mute **only** the `Music` bus (`AudioServer.SetBusMute(musicIdx, true)` + stop BGM playback).
  3. After capture, inspect `frame.wav` with Python stdlib `wave` + `struct` to record `wav_sample_rate`, `wav_duration_sec`, and normalized `wav_peak` (`> 0.005` on active combat/UI shots).

## 3. Isolated Environment & Zero Save Pollution

- Strip desktop display variables (`DISPLAY`, `WAYLAND_DISPLAY`, `WAYLAND_SOCKET`) before launching `xvfb-run`, and isolate `XDG_RUNTIME_DIR`, `XDG_DATA_HOME`, `XDG_CONFIG_HOME`, and `APPDATA` inside a `TemporaryDirectory`.
- In the game's composition root, force strictly in-memory storage for settings, campaign progress, and mid-run checkpoints whenever `--trailer-shot` is active so recording can never overwrite user saves.
- Use `--fixed-fps 60 --disable-vsync --write-movie <shot_dir>/frame.png` so simulation ticks, camera pans, and frame counts stay 100% deterministic regardless of host CPU/GPU speed.

## 4. In-Engine Choreography Invariants

- **Exact clip bounds**: Wait 2–3 frames after scene/locale setup, record `startFrame = Engine.GetProcessFrames()`, drive exactly `totalFrames` frames (`await NextFrameAsync()`), then record `endFrame = Engine.GetProcessFrames()` and print:
  ```text
  TRAILER_CLIP_RANGE shot=<id> start=<startFrame> end=<endFrame> fps=60
  ```
- **Silent simulation prewarm**: Advance the pure simulation step synchronously (`Advance` + view flush + `DrainEvents()`) before entering `RecordExactFramesAsync` so battles, upgrades, or boss encounters start in full motion on frame 0.
- **Map-size / sandbox transitions**: Before switching from a larger map/screen to a smaller sandbox map, clear active cell/entity selections and disable processing on the outgoing screen so HUD/inspector panels never index out-of-bounds for a single frame.
- **Sandbox atmosphere overrides**: If sandbox/demo runs lock phase timers to a huge constant (e.g., `9999s`), phase-derived dusk/night shaders stay near `0`. Provide a dedicated trailer-only atmosphere override hook (`SetTrailerAtmosphereOverride`) so dusk/night/climax lighting matches real late-game intensity.
- **Deterministic victory / peak spectacle**: Verify that recap or climax shots reach the intended state (e.g., boss alive during peak barrage, rift purification landing near the end of the shot, victory recap rather than accidental defeat).
