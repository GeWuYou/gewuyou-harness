---
name: gewuyou-art-asset-pipeline
description: Generate (native transparent PNG preferred, chroma-key fallback), de-slop direct, post-process, layer-integrity & gait audit, preview, and progressively integrate style-consistent 2D game art assets in batches from a project's style bible and manifest.
---

# 2D Art Asset Pipeline

Produce cohesive 2D game textures (units, buildings, props, portraits, scene plates, and sprites) in controlled batches without introducing AI-slop artifacts or breaking existing gameplay code, layout anchors, or smoke checks.

## 1. Inputs & Boundaries

- Read the target repository's style bible (color palette, lighting, outline style, facing direction, faction-glow accent rules) and asset manifest (`art_manifest.json` or equivalent) before generating assets.
- Respect read-only, preview-only, and `--limit no-commit` constraints; never commit, push, or alter asset scope without explicit authorization.
- Keep fallback guarantees intact: integrate each asset behind a lazy texture lookup so any unreplaced entity continues rendering its existing placeholder cleanly.

## 2. Anti-AI-Slop Direction Gate

Before locking any generation wave, apply the Art Director checklist in [anti-AI-slop direction](references/anti-ai-slop-direction.md):

- **3×3 exploration before lock**: Generate a 3-structure × 3-lighting-mood candidate matrix first; lock silhouette, value hierarchy, and palette temperature before batch fan-out.
- **Detail reduction**: Strip pre-baked VFX, painted water reflections, and high-frequency surface speckles before engine import so real-time shaders own dynamic motion and lighting.
- **70/20/10 value discipline & hue-shifted ramps**: Keep ~70% dark `<30%` luma floor, ~20% structural midtones, and ~10% bounded focal accents; use 5–9 step hue-shifted ramps (cool blue-violet shadows -> warm yellow/ivory highlights) rather than generic dark-slate + electric-cyan defaults.
- **Hard bans**: Never use raw AI-generated 9-slice UI chrome (route UI frames to deterministic procedural baking via `$gewuyou-game-ui-craft`), and never run Sobel/grayscale brightness-to-normal hacks on diffuse luma to fake 2D normal maps.

## 3. Style Anchoring & Dual Transparency Modes

- Prefer built-in `image-generator` subagents in small parallel batches (3–4 assets per wave).
- **Dual Transparency Modes** (final game assets must always be clean **32-bit transparent RGBA PNGs** — never commit raw colored backgrounds into engine directories):
  - **Mode B — Native Transparent PNG (Preferred on Nano Banana 3 / transparent-capable backends)**: Request native Alpha directly via `response_format: {"type": "image", "background": "transparent", "mime_type": "image/png"}`. This eliminates green/magenta spill on translucent fabrics, hair strands, and soft glow edges. Strictly forbid background trigger words (`checkerboard`, `green screen`, `solid background`, `white background`) anywhere in the prompt — **even in negative phrasing** (mentioning them activates checkerboard/backdrop priors). See Recipe H in [prompt recipes](references/prompt-recipes.md).
  - **Mode A — Chroma-Key Fallback**: When a backend lacks native Alpha, generate intermediate masters on a flat uniform chroma key (`#00FF00` bright green by default, or `#FF00FF` magenta when subjects contain green armor/foliage/effects) and let `scripts/process_art_asset.py` key, despill, and alpha-bleed them into transparent PNGs.
- **Anchor Freeze Before Fan-Out**: Never clone or reference an unverified asset for downstream batches—complete the structured plausibility audit on pilot/anchor assets first. Always crop a **single-frame style swatch** (1 sprite centered cleanly) rather than passing a multi-frame sprite sheet as reference for another unit, so line weight, material value range, and faction accent ratio (~15%–25% of silhouette) transfer without cloning another unit's pose choreography or weapon silhouette.
- Enforce strict target projection (e.g., 2D side-view facing right when required by the style bible), clean background isolation, and zero grid lines, cell borders, text labels, or ground drop shadows. See [prompt recipes](references/prompt-recipes.md).
- **Quota Guard (when using quota-limited web backends)**: Check the backend usage page before starting a wave and record timestamps/percentages in the manifest's `quota_guard` block; stop starting new waves at the soft-stop threshold (default 80%) and never exceed the hard-stop threshold (default 90%). When built-in image generation hits a resettable capacity window, compute the exact reset offset and arm a zero-token delayed wakeup hook via `schedule` (`DurationSeconds`) if authorized.

## 4. Automated Post-Processing & Layer Integrity Audit

Run `scripts/process_art_asset.py` and `scripts/audit_layer_integrity.py` (Python 3 + Pillow):

- **Key & Bleed Best Practices**: Supports `--key-color green|magenta` (Mode A) and `--bleed-px <N>` (default `2`, copying adjacent opaque RGB into `alpha == 0` border pixels while keeping `alpha == 0` to eliminate 1px dark/chroma bilinear filtering halos on both Mode A and Mode B outputs).
- **Static sprites** (`sprite`): Chroma-keys the flat key screen (`g - max(r, b)` for green; `min(r, b) - g` for magenta), suppresses key spill, clears isolated corner artifacts, crops to tight alpha bounds, normalizes to `--target-height` with uniform padding, and applies alpha bleeding.
- **UI 9-slice frames** (`nine-slice`): Retained only for legacy/fallback raster frames; prefer deterministic procedural 9-slice baking via `$gewuyou-game-ui-craft` to avoid asymmetric AI border soup.
- **Animated sprite sheets** (`spritesheet`): Slices `cols×rows` frames along pixel-density valleys (clearing thin gutter dividers automatically), cleans isolated JPEG/chroma specks, computes median standing height from upright rows so collapse/death frames retain true proportions, aligns frames horizontally (`--anchor-mode foot` aligns upright grounded frames by torso/pelvis center-of-mass so asymmetric strides never make the upper body lurch backward; `center` for hovering/airborne entities) and vertically to the bottom baseline, applies alpha bleeding, exports `{id}.png` + `{id}.sheet.json`, and optionally renders an animated preview GIF. Supports optional `"row_frames": [r0, r1, ...]` so individual rows (e.g., 6- or 8-frame loops alongside 4-frame idle/death) store variable frame counts cleanly.
- **Single-action strip splicing** (`splice-row`): Replaces a single action row inside an existing verified sprite sheet using a higher-resolution single-action strip (`8×1` or `6×1` single horizontal strip preferred for bipedal walks to avoid row-to-row duplication; `4×2` or `3×2` when aspect ratio favors 2 rows) keyed against an isolated single-frame reference swatch. Automatically preserves verified non-replaced rows and avoids shrinking characters when raised weapons extend taller in attack frames (`--strip-scale-ref auto`).
- **Layer Integrity Audit** (`scripts/audit_layer_integrity.py`): Run on every transparent PNG or batch directory before integration to block broken alpha/cutout layers:
  - **S1 Black-Core Pixels**: Catches RGB-cleared-but-alpha-kept pixels (`alpha >= 24`, `RGB <= 3`), both standalone (semi-transparent/boundary artifacts adjacent to colored art) and against `--reference <master.png>`.
  - **S2 Orphan Specks**: Flags disconnected 4-connected opaque islands (`area < 24px`, excluding the largest component) exceeding `--max-orphan-px` (default `40`).
  - **S3 Interior Straight Rectangular Cuts**: Flags interior opaque/transparent straight runs `>= 28px` along a single row/column while ignoring intentional canvas-border crops.
  - **S5 Transparent Edge Dark Halo (advisory / `--check-dark-halo`)**: Reports transparent border pixels (`alpha == 0` 8-adjacent to `alpha >= 24`) still carrying `(0, 0, 0)` RGB from missing alpha bleed.
- **Anti-slide & anti-strobe gait audit** (`audit-walk` / `--audit-walk-gait` + `preview-walk-scroll`): Quantitatively checks grounded bipedal walk rows for `torso_jitter_px <= 3.0`, `head_bob_range_px <= 10.0`, leg-span opening/closing range `>= 25px`, cyclic adjacent leg IoU diff `>= 40%`, cyclic near/far leg luminance sign flips `<= 2` (blocking frame-by-frame leg strobing), and at least two wide/narrow stride alternations per loop. `preview-walk-scroll` exports a scrolling-ground preview GIF at realistic in-game FPS and screen height.
- **Review overviews** (`sheets-overview`, `sprites-overview`): Renders side-by-side dual-faction recolor previews with ground reference lines, respecting per-row `row_frames`.
- **Black/white double-background physical matting** (`double-bg-matte`): Recovers exact semi-transparent Alpha and de-blacked RGB from identical pure-black (`#000000`) and pure-white (`#FFFFFF`) renders when native transparent PNG output is unavailable on translucent fabrics, hair strands, or glow halos, with optional outermost-frontier alpha shaving (`--erode-passes`) and `alpha_bleed`.
- **Video-to-spritesheet extraction & packing** (`extract-video` + `pack-frames`): Extracts candidate PNG frames from short motion clips via local `ffmpeg` with a numbered contact sheet (`#0`, `#1`, ...), then packs selected `--indices` into an aligned sprite sheet + `*.sheet.json` (with optional chroma-keying and `spritefusion-pixel-snapper` grid quantization).
- **Deterministic row mirroring & declarative recipes** (`mirror-row` + `run-recipe`): Mirrors a verified directional row horizontally or vertically around `anchor_x_ratio` to synthesize opposite-facing rows without spending extra generation calls, and executes repeatable JSON post-processing recipes (`schema: 1`) end-to-end.
- **Zero-dependency offline HTML workbench** (`export-workbench`): Generates a standalone single-file HTML sprite inspector and WASD test sandbox (`topdown` and `sidescroller` modes) with 5-backdrop switching, onion-skin overlay, per-frame X/Y offset nudging, bad-frame exclusion, and client-side adjusted PNG / `*.sheet.json` / `offsets.json` export.

## 5. Mandatory Plausibility & Animation QA Gate

Do NOT rely on a casual glance at an overview sheet before integrating or scaling out a style anchor:

- Run `scripts/audit_layer_integrity.py` on exported layers and score animated locomotion/idle loops against the 100-point 7-dimension rubric in [character animation QA](references/character-animation-qa.md) (`>= 90` required with **0 hard-fail vetoes**; remember **technical metric pass != visual sign-off**).
- Visually inspect every generated overview PNG (and spot-check animated GIFs / zoomed walk strips at target 64/128/256px screen sizes) via image reading, and **emit an explicit per-asset, per-row Pass/Fail checklist** (see table template in [prompt recipes](references/prompt-recipes.md)) covering all six dimensions:
  1. **Idle**: Stable center of mass, locked orientation, holding the asset's exact signature weapon/emitter.
  2. **Walk / Move**: Bipedal grounded units must pass `audit-walk`, meet [character animation QA](references/character-animation-qa.md), and demonstrate a **complete alternating stride** (4-phase `Contact R -> Passing -> Contact L -> Passing`, or full 8-phase `Contact R -> Down R -> Passing R -> Up R -> Contact L -> Down L -> Passing L -> Up L`)—reject frozen-leg sliding (`leg_span_range_px < 25`), ipsilateral limb sync, both-feet-airborne walks, half-stride hops, or identical near/far silhouettes; hovering/thruster units must keep continuous plumes across all frames (`torso jitter <= 3px` for upright grounded units).
  3. **Attack**: Uses the **same** signature weapon/emitter as Idle/Walk (never morphs into a generic rifle); melee strikes must clearly extend/reach in front of guards or shields toward the target with compact arc VFX inside cell bounds.
  4. **Death Physics**: Follows **one continuous single-direction physical trajectory** across all frames (e.g., backward fall stays head-left / feet-right face-up from Frame 1 to Frame 4; reject forward-kneel -> backward-fall -> face-down flips, disconnected standing props beside a corpse, or pure-black detail-less blobs).
  5. **Anatomy & Identity**: Weapons never vanish mid-collapse; face/outfit/limb counts never mutate; legless hovering units remain legless throughout Death.
  6. **Transparency & Edges**: Clean 32-bit transparent RGBA PNG passing `audit_layer_integrity.py` (S1/S2/S3 pass, S5 alpha-bled), zero green/magenta spill, unclipped silhouettes, aligned baseline.
- **Hard Gate**: Any `FAIL` row or animation veto blocks engine integration of that asset and forbids using it as an anchor for subsequent batches until regenerated and re-audited.

## 6. Animation Source & License Hygiene

- Prefer right-sized, license-clean animation pipelines over brute-forcing tiny multi-frame sprite sheets from raw diffusion outputs:
  - **Layered mesh live portraits**: Route talking/breathing busts and character portraits to `$gewuyou-live2d-portrait`.
  - **3D-to-Pixel / SDF baking**: Route consistent multi-angle micro-units, mechanical turrets, and analytic-normal pixel sprites to SDF 3D-to-Pixel or Blender low-poly pixel baking (`$gewuyou-vfx-workbench`).
  - **MIT-licensed extraction & shading**: When extracting cutouts or pixel sprites, favor MIT-licensed tools (e.g., `ToonOut`) paired with explicit palette quantization and analytic normals rather than opaque post-filters.
- **License boundary**: Never bundle unverified non-commercial, research-only, or restrictive community-licensed AI model weights into shipped game builds or runtime dependencies.

## 7. Progressive Integration & Provenance

- Wire assets through a centralized registry/cache that performs one-time CPU faction recoloring per `(resourcePath, teamRgb, flashFlag)` when per-draw shader variation is unavailable.
- Preserve existing hitbox/silhouette anchor constants and UI content margins when replacing visuals so gameplay layout and smoke checks remain invariant.
- Record every integrated file, generator tool, transparency mode, post-processing summary, and status in the repository's provenance ledger (such as `SOURCE.md`) and asset manifest.
- Validate each completed batch with the project's import, build, test, and smoke suite (plus authorized GUI screenshot capture and clean runtime teardown when applicable), reporting headless, GUI, and export results separately.
