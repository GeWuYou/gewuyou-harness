---
name: gewuyou-art-asset-pipeline
description: Generate, chroma-key post-process, preview, and progressively integrate style-consistent 2D game art assets (static sprites, 9-slice UI panels, and animated sprite sheets) in batches from a project's style bible and manifest.
---

# 2D Art Asset Pipeline

Produce cohesive 2D game textures (units, buildings, bosses, UI panels) in controlled batches without breaking existing gameplay code, layout anchors, or smoke checks.

## 1. Inputs & Boundaries

- Read the target repository's style bible (color palette, lighting, outline style, facing direction, faction-glow accent rules) and asset manifest (`art_manifest.json` or equivalent) before generating assets.
- Respect read-only, preview-only, and `--limit no-commit` constraints; never commit, push, or alter asset scope without explicit authorization.
- Keep fallback guarantees intact: integrate each asset behind a lazy texture lookup so any unreplaced entity continues rendering its existing placeholder cleanly.

## 2. Style Anchoring & Batch Generation

- Prefer built-in `image-generator` subagents in small parallel batches (3–4 assets per wave).
- **Two-Stage Transparency Best Practice**: Final game assets MUST always be clean **32-bit transparent RGBA PNGs** (never commit raw colored backgrounds into engine directories). Because RGB image generators lack native Alpha and often draw fake checkerboards when asked for transparency, generate intermediate masters on a flat uniform chroma key (`#00FF00` bright green by default, or `#FF00FF` magenta when subjects contain green armor/foliage/effects) and let the post-processor convert them into clean transparent PNGs.
- **Anchor Freeze Before Fan-Out**: Never clone or reference an unverified asset for downstream batches—complete the structured plausibility audit on pilot/anchor assets first. Always crop a **single-frame style swatch** (1 sprite centered on the key background) rather than passing a multi-frame sprite sheet as reference for another unit, so line weight, material value range, and faction accent ratio (~15%–25% of silhouette) transfer without cloning another unit's pose choreography or weapon silhouette.
- Enforce strict 2D side-view facing right, flat uniform chroma-key background, and zero grid lines, cell borders, text labels, or ground drop shadows. See [prompt recipes](references/prompt-recipes.md).
- **Quota Guard (when using quota-limited web backends)**: Check the backend usage page before starting a wave and record timestamps/percentages in the manifest's `quota_guard` block; stop starting new waves at the soft-stop threshold (default 80%) and never exceed the hard-stop threshold (default 90%). When built-in image generation hits a resettable capacity window, compute the exact reset offset and arm a zero-token delayed wakeup hook via `schedule` (`DurationSeconds`) if authorized.

## 3. Automated Post-Processing

Run `scripts/process_art_asset.py` (Python 3 + Pillow):

- **Key & Bleed Best Practices**: Supports `--key-color green|magenta` and `--bleed-px <N>` (default `2`, copying adjacent opaque RGB into `alpha == 0` border pixels while keeping `alpha == 0` to eliminate 1px dark/chroma bilinear filtering halos).
- **Static sprites** (`sprite`): Chroma-keys the flat key screen (`g - max(r, b)` for green so cyan `#00F0FF` glow stays intact; `min(r, b) - g` for magenta), suppresses key spill, clears isolated corner artifacts, crops to tight alpha bounds, normalizes to `--target-height` with uniform padding, and applies alpha bleeding.
- **UI 9-slice frames** (`nine-slice`): Extracts and keys the panel border, resizes to `--size`, optionally 4-quadrant symmetrizes corners so engine `StyleBox` 9-slice margins stretch cleanly, and applies alpha bleeding.
- **Animated sprite sheets** (`spritesheet`): Slices `cols×rows` frames along pixel-density valleys (clearing thin gutter dividers automatically), cleans isolated JPEG/chroma specks, computes median standing height from upright rows so collapse/death frames retain true proportions, aligns frames horizontally (`--anchor-mode foot` aligns upright grounded frames by torso/pelvis center-of-mass so asymmetric strides never make the upper body lurch backward; `center` for hovering/airborne entities) and vertically to the bottom baseline, applies alpha bleeding, exports `{id}.png` + `{id}.sheet.json`, and optionally renders an animated preview GIF. Supports optional `"row_frames": [r0, r1, ...]` so individual rows (e.g., 6- or 8-frame loops alongside 4-frame idle/death) store variable frame counts cleanly.
- **Single-action strip splicing** (`splice-row`): Replaces a single action row inside an existing verified sprite sheet using a higher-resolution single-action strip (`8×1` or `6×1` single horizontal strip preferred for bipedal walks to avoid row-to-row duplication; `4×2` or `3×2` when aspect ratio favors 2 rows) keyed against an isolated single-frame reference swatch. Automatically preserves verified non-replaced rows and avoids shrinking characters when raised weapons extend taller in attack frames (`--strip-scale-ref auto`).
- **Anti-slide & anti-strobe gait audit** (`audit-walk` / `--audit-walk-gait` + `preview-walk-scroll`): Quantitatively checks grounded bipedal walk rows for `torso_jitter_px <= 3.0`, `head_bob_range_px <= 10.0`, leg-span opening/closing range `>= 25px`, cyclic adjacent leg IoU diff `>= 40%`, cyclic near/far leg luminance sign flips `<= 2` (blocking frame-by-frame leg strobing), and at least two wide/narrow stride alternations per loop. `preview-walk-scroll` exports a scrolling-ground preview GIF at realistic in-game FPS and screen height.
- **Review overviews** (`sheets-overview`, `sprites-overview`): Renders side-by-side dual-faction recolor previews (e.g., Friendly Cyan vs Enemy Crimson) with ground reference lines, respecting per-row `row_frames`.

## 4. Mandatory Plausibility Review Gate

Do NOT rely on a casual glance at an overview sheet before integrating or scaling out a style anchor:

- Visually inspect every generated overview PNG (and spot-check animated GIFs / zoomed walk strips) via image reading, and **emit an explicit per-asset, per-row Pass/Fail checklist** (see table template in [prompt recipes](references/prompt-recipes.md)) covering all six dimensions:
  1. **Idle**: Stable center of mass, right-facing `+X`, holding the asset's exact signature weapon/emitter.
  2. **Walk / Move**: Bipedal grounded units MUST pass `audit-walk` and demonstrate a **complete alternating stride** (4-phase `Contact R -> Passing -> Contact L -> Passing`, or full 8-phase `4×2` `Contact R -> Down R -> Passing R -> Up R -> Contact L -> Down L -> Passing L -> Up L`)—reject frozen-leg sliding (`leg_span_range_px < 25`), half-stride hops, or identical near/far silhouettes; hovering/thruster units must keep continuous plumes across all frames (`torso jitter <= 3px` for upright grounded units).
  3. **Attack**: Uses the **same** signature weapon/emitter as Idle/Walk (never morphs into a generic rifle); melee strikes must clearly extend/reach in front of guards or shields toward the target with compact electric/kinetic arc VFX inside cell bounds.
  4. **Death Physics**: Follows **one continuous single-direction physical trajectory** across all frames (e.g., backward fall stays head-left / feet-right face-up from Frame 1 to Frame 4; reject forward-kneel -> backward-fall -> face-down flips, disconnected standing props beside a corpse, or pure-black detail-less blobs).
  5. **Anatomy & Identity**: Weapons never vanish mid-collapse; legless hovering units remain legless throughout Death.
  6. **Transparency & Edges**: Clean 32-bit transparent RGBA PNG, zero green/magenta spill, unclipped silhouettes, aligned baseline.
- **Hard Gate**: Any `FAIL` row blocks engine integration of that asset and forbids using it as an anchor for subsequent batches until regenerated and re-audited.

## 5. Progressive Integration & Provenance

- Wire assets through a centralized registry/cache that performs one-time CPU faction recoloring per `(resourcePath, teamRgb, flashFlag)` when per-draw shader variation is unavailable.
- Preserve existing hitbox/silhouette anchor constants and UI content margins when replacing visuals so gameplay layout and smoke checks remain invariant.
- Record every integrated file, generator tool, post-processing summary, and status in the repository's provenance ledger (such as `SOURCE.md`) and asset manifest.
- Validate each completed batch with the project's import, build, test, and smoke suite (plus authorized GUI screenshot capture and clean runtime teardown when applicable), reporting headless, GUI, and export results separately.
