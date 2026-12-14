---
name: gewuyou-vfx-workbench
description: Build, render isolated headless/Xvfb visual previews, quantitatively audit silhouette/luma craft, and integrate GPU 2D VFX, gl_compatibility shaders, and hitstop/camera-trauma feel via GeWuYou.GFramework.Godot.Vfx.
---

# 2D Vector & GPU VFX Workbench

Create, inspect, and upgrade procedural 2D visual assets and GPU VFX in Godot .NET (`gl_compatibility`) through an isolated headless preview loop, objective craft metrics, and reusable framework primitives (`GeWuYou.GFramework.Godot.Vfx`).

## 1. Inputs & Boundaries

- Read the target repository's `AGENTS.md`, art style bible, shader guidelines, and file-size / analyzer rules before editing.
- Keep preview captures strictly inside isolated Linux `xvfb-run` or headless pipelines; never launch visible desktop windows without explicit approval.
- Respect read-only, preview-only, and `--limit no-commit` boundaries. Keep generated preview PNGs and audit reports under ignored `artifacts/` or `.local/` directories.

## 2. Isolated Preview Workbench Loop

When adding or revising procedural 2D units, structures, or VFX layers:

1. **Author an isolated preview harness** (e.g., `game/tools/AssetPreviewHarness.tscn` + `.cs`):
   - Render each specimen centered on a neutral dark reference canvas (e.g., `#12161E`) at a fixed specimen size (e.g., `192×192`), reusing the exact production renderer calls rather than mock drawings.
   - Export individual specimen PNGs, category contact sheets, and a machine-readable `preview_manifest.json` (`schemaVersion`, `backgroundRgb`, `specimens[]`).
2. **Expose a deterministic CLI wrapper** (e.g., `scripts/dev.py render-preview --all [--filter <key>] [--audit] --out artifacts/vector-preview`) that runs under isolated Xvfb (`xvfb-run -a`).
3. **Run quantitative craft audit** (`audit_vector_craft.py`; thresholds in [craft checks](references/craft-checks.md)):
   - Non-empty silhouette coverage within target bounds (catches invisible or solid-fill regressions).
   - Edge clipping margin (`>= 4 px` around non-background pixels unless intentionally full-bleed).
   - Foreground-to-background luminance contrast floor.
   - Luma hierarchy discipline (dominant structural tone vs mid-tone trim vs bounded bright accent pixels).
   - Fix hard failures (empty, clipped, or low-contrast specimens) before integrating or committing.

## 3. `GeWuYou.GFramework.Godot.Vfx` Integration

Prefer the opt-in `GeWuYou.GFramework.Godot.Vfx` package over ad-hoc per-game copies:

- **Sprite-sheet manifests (`GFramework.Godot.Vfx.Sprites`)**: Parse schema v1 JSON via `SpriteSheetManifestParser.Parse` and build zero-copy `AtlasTexture` frames via `SpriteFramesBuilder.Build`.
- **Choreography & game feel (`GFramework.Godot.Vfx.Choreography`)**:
  - `ActTimelinePlayer`: deterministic multi-beat VFX/SFX/hitstop/trauma sequencing.
  - `HitstopController`: visual-only local hitstop scaling (`ScaledDeltaSeconds`) — **never** mutate global `Engine.TimeScale` or authoritative simulation ticks.
  - `CameraTraumaController`: quadratic `shake = trauma^2` deterministic shake with linear decay and output-amplitude `ReducedMotionScale`.
- **Budgeted VFX pooling (`GFramework.Godot.Vfx.Pooling`)**:
  - Mount a dedicated `GodotVfxService` child node (owning scene-tree thread only; no re-entrant spawns inside lifecycle callbacks).
  - Bind `Density` to `FeedbackDensityGovernor.Density` and `ReducedMotion` to accessibility settings.
  - Subclass `GodotVfxInstance` to pool `GpuParticles2D` + additive glow quads instead of runtime `Instantiate`/`QueueFree` churn.
- **Embedded `gl_compatibility` shaders (`GFramework.Godot.Vfx.Shaders`)**:
  - `GodotVisualShaders.CreateEntityTintRimFlashMaterial()` for GPU faction tint, biome tint, 1px rim highlight, and hit-flash (replaces CPU `Image.GetData()` recolor copies).
  - `GodotVisualShaders.CreateDualLayerGlowMaterial()` for `blend_add, unshaded` core + halo energy glows.
  - `GodotVisualShaders.CreatePaletteMaskMaterial()` for RGB-channel mask palette swapping.

## 4. `gl_compatibility` Shader & Layering Hygiene

Verify these invariants whenever writing or reviewing 2D Godot shaders and layers (see [craft checks](references/craft-checks.md)):

- **No double texture multiply**: In Godot 4 `canvas_item` `fragment()`, `COLOR` already contains `texture(TEXTURE, UV) * modulate`. Capture `varying vec4 v_modulate;` in `vertex() { v_modulate = COLOR; }`, sample `texture(TEXTURE, UV)` once, and apply `v_modulate` once.
- **Unmodulated alpha rim domain**: Compute silhouette rim edges strictly against raw `texture(TEXTURE, UV).a` vs neighbor texture alpha so node fade-outs never erase rim outlines.
- **Ascending `smoothstep` bounds**: Always call `smoothstep(low, high, x)` with `low < high` (invert via `1.0 - smoothstep(0.0, r, d)`) to avoid undefined cross-driver GLSL behavior.
- **Foreground vs ground Z-order split**: Place ground decals and terrain light pools behind entities (`ShowBehindParent = true` or lower layer), and place muzzle flashes, hit bursts, beams, and additive glows strictly above entities — never put foreground bursts on a `ShowBehindParent = true` node.
- **Y-Sort safety**: Do not force fixed `ZIndex` layers over Y-sorted entity trees unless explicitly intended as top-most HUD/telegraph overlays.
- **Mipmap discipline**: Enable `mipmaps/generate=true` on scaled world sprites/tiles to prevent downscale shimmer, while keeping `mipmaps/generate=false` on pixel-exact 9-slice UI panels and rig part atlases.

## 5. Verification Before Delivery

- Run the preview workbench and craft audit (`--all --audit`), inspect summary metrics, and verify zero hard failures.
- Run the repository's full scoped check/acceptance command (build, unit tests, import, native smoke) and confirm zero new analyzer warnings, zero file-size regressions, and clean `gl_compatibility` Xvfb captures.
