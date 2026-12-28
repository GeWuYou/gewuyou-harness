---
name: gewuyou-game-trailer-pipeline
description: Plan, choreograph, capture offscreen (Godot Movie Maker / Xvfb), beat-sync mix (BGM stems + pure SFX), package multi-platform variants (16:9 master, 20MB-capped chat share, 9:16 portrait, covers/end-cards), and quantitatively/visually audit real-gameplay game trailers.
---

# Real-Gameplay Game Trailer Pipeline

Build a reproducible, in-engine game trailer production pipeline: deterministic gameplay choreography, offscreen lossless video + pure-SFX capture, beat-synced multi-stem BGM mixing, multi-platform packaging (16:9 master, <=20 MB chat share, 9:16 portrait, covers, end-cards), and automated quantitative + visual QA.

## 1. Inputs & Boundaries

- Read the target repository's `AGENTS.md`, art style bible, audio architecture, localization catalogs, and analyzer/file-size rules before writing choreography or tooling.
- Run capture strictly inside isolated offscreen environments (e.g., Linux `xvfb-run`) with strictly in-memory settings/saves so recording never pollutes user progress or launches intrusive desktop windows.
- Keep raw lossless frame/WAV captures out of Git (under ignored `artifacts/` or `.local/` directories).
- Respect read-only, preview-only, and `--limit no-commit` constraints; never commit, push, or install host packages (`ffmpeg`, `git-lfs`, etc.) without explicit authorization.
- Keep player-facing trailers, covers, and end-cards free of developer/engine disclaimers unless explicitly requested.

## 2. Storyboard, Act Arc & BPM Grid

Design the trailer as a concise 50–80 s gameplay narrative anchored to the game's actual music tempo (BPM):

1. **Follow a clear escalation arc**:
   - **Act 1 — Hook & Identity (6–10 s)**: Immediate iconic live-engine scene establishing visual craft and genre within 3 seconds.
   - **Act 2 — Core Loop (10–14 s)**: Readable player decision-making (resource, movement, placement, or combat loop) with real HUD feedback.
   - **Act 3 — Depth & Progression (10–14 s)**: Upgrades, terrain/synergy choices, or build variety shown in action rather than static text walls.
   - **Act 4 — Escalation & Climax (16–24 s)**: High-pressure siege, night/boss encounter, or counter-push showcasing peak spectacle (HUD-off option for maximum clarity).
   - **Act 5 — Rapid Feature Montage (6–10 s)**: Crisp 1.5–2.5 s cuts covering campaign/progression, customization, live codex/sandbox, and co-op/recap modes.
   - **Act 6 — Brand End-Card (6–8 s)**: High-contrast emblem, title, core pillars, and mode summary aligned with the game's typography and palette.
2. **Lock shot durations to musical bars**: Choose clip lengths that align cleanly to the BGM stem BPM so transitions land on musical downbeats.
3. **Split locale-sensitive vs shared climax shots**: Mark UI/HUD/menu shots as `locale_sensitive=true` (captured once per target locale) and HUD-off combat climax shots as `locale_sensitive=false` (captured once and reused across languages).

## 3. In-Engine Choreography & Offscreen Capture

Follow [Godot Movie Maker capture guide](references/godot-movie-maker-capture.md) for engine-specific pitfalls:

1. **Expose isolated trailer CLI flags** (e.g., `--trailer-shot <id>` and `--trailer-locale <locale>`) that switch persistence to strictly in-memory storage and skip normal smoke audio muting.
2. **Prewarm before rolling**: Advance simulation/setup silently before recording so every shot starts immediately on action (no dead loading frames, empty build-up, or delayed modals).
3. **Emit exact frame bounds**: Record a fixed process-frame window (`total_frames = round(duration_sec * fps)`) and print a machine-readable marker:
   ```text
   TRAILER_CLIP_RANGE shot=<id> start=<start_frame> end=<end_frame> fps=<fps>
   ```
   followed by a dedicated pass marker (e.g., `<PROJECT>_TRAILER_SHOT_PASS`).
4. **Capture lossless video + pure SFX**: Mute **only** the `Music` bus in-engine while keeping `Master`/`SFX`/`UI` unmuted so Movie Maker writes lossless PNG frames plus clean 48 kHz stereo SFX WAV without BGM discontinuities across cuts. Verify `wav_peak > 0.005` and exact recorded resolution after each shot.
5. **Support fast iteration**: Provide `--variants`, `--shots`, `--reuse-raw`, and `--skip-compose` flags so copy, overlay, or mix adjustments re-compose in seconds without re-running the engine.

## 4. Beat-Synced Mixing & Multi-Platform Packaging

Follow [FFmpeg mixing & packaging guide](references/ffmpeg-mix-and-packaging.md) for exact filter graphs and edge-case fixes:

1. **Continuous multi-stem BGM + SFX ducking**: Crossfade game music stems across the full duration, layer climax stems on beat with `adelay`, concatenate per-shot pure SFX WAVs, duck BGM beneath SFX via `sidechaincompress`, and normalize the master bus with `loudnorm=I=-14:TP=-1.5:LRA=9`.
2. **Same-source procedural visual packaging**: Render captions, covers, portrait chrome, and end-cards at 2x supersampled resolution (`LANCZOS` downsample) using the game's own bundled fonts, emblem, and palette.
3. **Produce target platform deliverables**:
   - **16:9 Master (`1920x1080 @ 60fps`)**: `h264`, `yuv420p`, `aac 192k 48kHz`, `+faststart` (per locale).
   - **Chat / Mobile Share (`<= 20 MB`)**: Two-pass `1080p30` bitrate-budgeted encode (target `~17.5 MB` for safety margin).
   - **9:16 Vertical Portrait (`1080x1920 @ 60fps`)**: Use **fit-width 16:9 (`1080x608`)** over a darkened blurred ambient backdrop + branded chrome for UI/HUD/menu shots (zero UI clipping), and **zoomed center crop (`1080x960`)** only for HUD-off combat climax shots.
   - **Covers (`1920x1080` PNG) & QA Contact Sheets**: Shift hero combat frames away from the typography column under a seamless full-height directional scrim.

## 5. Mandatory Quantitative & Visual QA Gates

Never deliver uninspected video exports. Run both automated media checks and visual inspection:

1. **Automated Media Audit (`TRL001–TRL005`, via GForge)**:
   Delegate quantitative trailer validation and review staging to **GForge** (CLI-first `gforge trailer` / `gforge stage` / `gforge review --json`, lean 6-tool MCP Core Facade `gf_audit`/`gf_inbox`/`gf_feedback`/`gf_deliver` with optional `--profile mediaqa`, and Studio `Media & VFX QA` at `/w/<slug>/media-qa`):
   ```bash
   gforge trailer audit \
     --manifest path/to/trailer_manifest.json \
     [--raw-dir path/to/raw] \
     [--json]
   ```
   (Also supports workspace IDs `gforge trailer audit --workspace <slug> <id>` and single-file inspection `--file path/to/trailer.mp4`.)
   Verifies video codec/pixel format/resolution/fps (`TRL001`), exact duration tolerance (`TRL002`), file size & chat `<= 20 MB` cap (`TRL003`), audio codec/sample rate/loudness/no-clipping (`TRL004`), and optional raw frame count & non-silent SFX WAV peaks (`TRL005`).
2. **Generate QA Contact Sheets & Stage for Studio Review**:
   ```bash
   gforge trailer contact-sheet path/to/trailer.mp4 \
     --out path/to/contact_sheet.png --cols 4 --rows 3 [--json]
   gforge stage path/to/contact_sheet.png path/to/trailer.mp4 \
     --domain mediaqa --title "Trailer QA" [--preview-store <uri>] --json
   ```
3. **Visual & Copy Inspection**: Inspect every contact sheet, cover image, and end-card (delegate bulk screenshot inspection to a read-only visual QA subagent in long sessions):
   - Zero HUD/modal clipping on 9:16 portrait frames.
   - Strong text contrast on covers and captions (no washed-out scrims or hard horizontal seams).
   - Every climax shot hits its intended gameplay beat (boss/action visible, victory/target outcome achieved, zero blank frames).
   - Clean player-facing copy free of stray engine/debug disclaimers.

## 6. Archiving & Repository Hygiene

- Keep raw lossless PNG/WAV captures (`raw/`) and intermediate `_work/` clips in gitignored paths (`artifacts/` or `.local/`).
- When archiving finalized trailers inside a repository, track large `.mp4` files with **Git LFS** (configuring `.gitattributes` before `git add` and verifying LFS pointers with `git lfs ls-files`) or publish them to the host's package/release registry instead of bloating plain Git history.
- Keep lightweight covers, contact sheets, and a sanitized `trailer_manifest.json` (using repo-relative filenames with zero absolute machine paths) alongside an archive `README.md`.
- Guard optional Pillow tests in CI with `@unittest.skipIf(Image is None, ...)` when bare CI containers omit Pillow.
