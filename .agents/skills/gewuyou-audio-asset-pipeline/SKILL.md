---
name: gewuyou-audio-asset-pipeline
description: Design, synthesize, layer (CC0 field recordings + procedural DSP/Modal), acoustically audit, audition in GForge Studio Audio Lab, and export multi-variant game SFX/ambient packs with engine manifests and provenance ledgers.
---

# Hybrid Procedural & Layered Audio Pipeline

Produce cohesive, reproducible game sound effects and ambient loops by combining editable procedural synthesis layers (oscillators, FM, filtered noise, modal struck resonators, Karplus-Strong plucks) with optional screened CC0 field recordings—without opaque black-box audio models.

## 1. Inputs & Boundaries

- Read the target repository's audio architecture, bus layout, existing provenance ledger (`SOURCE.md`, `LICENSE.txt`), and cue inventory before designing or regenerating sounds.
- Respect read-only, preview-only, and `--limit no-commit` constraints; never commit, push, or overwrite verified CC0/recorded assets without explicit authorization.
- Keep authoring recipes and raw CC0 source archives outside packaged game bundles (e.g., `art/audio_synth/` or workspace `.gforge/audio/` for recipes and ignored `.local/` for scratch renders).

## 2. Acoustic Palette & Layered Recipe Design

Design cues as editable JSON recipes (see [recipe schema](references/recipe-schema.md)) rather than one-off opaque renders:

1. **Set the world's material palette**: Define shared frequency bounds, sample rate (uniform `24000 Hz` or `44100 Hz` 16-bit mono PCM for SFX; seamless loop for ambient beds), and dominant material resonances (e.g., brass/stone modal partials, sci-fi FM/bandpass transients, gothic steel/wood foley).
2. **Compose by physical layers**: Build each sound from distinct editable layers:
   - **Attack / transient**: Crisp CC0 foley slice or high-passed noise/modal strike.
   - **Body / material**: Modal resonant partials, FM tone, or pitched sample layer.
   - **Weight / low-end**: Short pitch-dropping sine/triangle sub-body (high-passed above `40 Hz` to avoid mud).
   - **Tail / air**: Band-limited filtered noise or short decay tail that ends cleanly.
3. **Prevent repetition fatigue**: Author `3` seeded variants (`{id}.wav`, `{id}_2.wav`, `{id}_3.wav`) for high-frequency combat, footstep, impact, and weapon cues; keep rare milestone/UI cues at `1–2` variants.
4. **Sync with visual beats**: When an effect exposes hit/action beat timings (e.g., `act.hits`), align the cue's loudest peak within `<= 25 ms` of the visual contact beat.

## 3. Render, Audit & Audition Loop (via GForge)

Delegate rendering, acoustic QA gating, candidate staging, and interactive auditioning to **GForge** (CLI-first `gforge audio` / `gforge observe` / `gforge stage` / `gforge review --json`, pure-Go synthesis & WAV/ZIP loader with optional `ffmpeg` on `PATH` for `.ogg`/`.mp3` decoding, lean 6-tool MCP Core Facade `gf_context`/`gf_inbox`/`gf_feedback`/`gf_audit`/`gf_deliver`/`gf_schema` with optional `--profile audio`, and Studio `Audio Lab` at `/w/<slug>/audio`):

1. **Render + Export Manifest**:
   ```bash
   gforge audio render <recipes.json> \
     --out <sfx-output-dir> \
     [--sources-dir <cc0-source-dir>] \
     --manifest <audio_manifest.json> \
     --res-prefix <res://assets/audio/sfx> \
     [--sha256 <outputs.sha256>] \
     [--json]
   ```
   For workspace-managed packs, use `gforge audio sample` / `gforge audio save` / `gforge audio export --workspace <slug> <id> [--deliver]` (or MCP `gf_audio_save` / `gf_audio_export`). Every cue is normalized to its category RMS target under a `-1.0 dBFS` peak ceiling with an engine-ready `audio_manifest.json` (variants, voice group, cooldown, concurrency cap, jitter, bus).
2. **Automated Acoustic QA Gate (Mandatory)**:
   ```bash
   gforge audio audit <sfx-output-dir-or-pack-id> \
     [--workspace <slug>] \
     [--manifest <audio_manifest.json>] \
     [--vfx-beats <beats.json>] \
     [--json]
   ```
   Verifies finite non-empty waveforms, DC offset `< 0.01`, click-free start/end edges, peak `<= -1.0 dBFS`, category RMS band compliance, seamless loop boundary continuity, and optional beat-to-peak sync (`<= 25 ms`). Fix any failure in the recipe and re-render; never silence failures.
3. **Human Ear Audition & Pluggable Staging (GForge Studio `Audio Lab`)**:
   Stage candidate takes from any local worktree or scratch directory without hardcoding paths (`gforge stage ./takes/*.wav --domain audio --preview-store cas://local --json`, or custom `dir://...`/`repo://...` URI), inspect observed repository audio banks (`gforge observe --domain audio --json`), and open Studio (`/w/<slug>/audio`) for zero-modal batch table auditioning (`Space`/`S`/`L`), Canvas2D waveforms, and structured Approve/Revise/Drop feedback (`gforge review inbox --domain audio --json`, configurable `--review-store`).

## 4. Engine Integration & Provenance

- Wire exported `audio_manifest.json` into the runtime audio catalog (multi-variant non-repeating playback + per-cue cooldown, polyphony cap, and procedural fallback when a baked file is absent).
- Ensure the project's audio bus layout protects dynamic range (e.g., `Master` Limiter, combat/SFX bus protection, dedicated `Ambient` bus when ambient loops are active).
- Record every recipe script, external CC0 pack title/author/license URL, and SHA-256 checksum in the repository's provenance ledger (`SOURCE.md` and `LICENSE.txt`).
- Run the target repository's build, test, import, and smoke checks after integrating audio changes.
