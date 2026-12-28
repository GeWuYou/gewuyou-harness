---
name: gewuyou-vfx-workbench
description: Build, render isolated headless/Xvfb visual previews, quantitatively audit silhouette/luma craft, and iterate two-buffer code-as-clay pixel VFX, SDF 3D-to-pixel units, analytic 2D normals/semantic maps, gl_compatibility shaders, and hitstop/camera-trauma feel via GeWuYou.GFramework.Godot.Vfx.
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
3. **Run quantitative craft audit (`VFX001–VFX005`, via GForge)** (CLI-first `gforge vfx audit <preview_manifest.json|specimen.png>`, `gforge stage <pngs...> --domain mediaqa --preview-store <uri> --json`, `gforge review inbox --domain mediaqa --json`, lean 6-tool MCP Core Facade `gf_audit`/`gf_inbox`/`gf_deliver` with optional `--profile mediaqa`, and Studio `Media & VFX QA` at `/w/<slug>/media-qa`; thresholds in [craft checks](references/craft-checks.md)):
   - Non-empty silhouette coverage within target bounds (catches invisible or solid-fill regressions).
   - Edge clipping margin (`>= 4 px` around non-background pixels unless intentionally full-bleed).
   - Foreground-to-background luminance contrast floor.
   - Luma hierarchy discipline (dominant structural tone vs mid-tone trim vs bounded bright accent pixels).
   - Fix hard failures (empty, clipped, or low-contrast specimens) before integrating or committing.
4. **Interactive preview workbench upgrades**:
   - Extend `AssetPreviewHarness` with A/B parameter snapshot toggling (`1` / `2` / `Tab`) so visual tuning is compared side by side without losing the previous baseline.
   - Include a background switcher (dark neutral, mid-gray, light, and biome reference swatches) to catch halo fringes and silhouette drop-outs early.
   - Include a **Clay / Normal debug view** (neutral `#808080` gray albedo + orbiting white light, plus raw normal/metallic channel inspection) for lit 2D assets.
   - Include a **target-dummy hit-beat sandbox** (spring sway, hit-flash, directional knockback, debris burst) to inspect combat timing and impact feel in isolation.

## 3. Two-Buffer Code-as-Clay Pixel VFX & Act Timing

For crisp, hand-crafted pixel VFX and character-coupled combat effects (conceptual reference: MIT `Jeff-FX-forge` & `pixelfx-godot`):

- **Two-buffer separation**: Render every effect into two distinct buffers — a `Color` buffer (opaque, 4x4 ordered-dithered, or translucent body strokes) and an `Additive Light` buffer (bloom, plasma cores, sparks, energy halos). Compositing light additively on top keeps silhouette values crisp instead of washing out the body into milky white.
- **Code-as-clay iteration loop**: Treat procedural pixel-VFX scripts as sculptable clay: `draft -> render contact sheet -> visual inspect -> refine`. Inspect full frame strips at 1x and 2x scale before wiring into gameplay scenes.
- **Swappable hue-shifted ramps & deterministic hashes**: Drive colors through swappable hue-shifted palette ramps (cool-shifted shadows -> saturated midtones -> warm-shifted highlights) and seed every stochastic emitter deterministically so golden-frame hashes lock visual output against regressions.
- **Act Timing Contract**: Bind character-coupled VFX, animation, SFX, hitstop, and camera trauma through one explicit timing contract — `windup`, `hits(t, freeze)`, and `recovery` — driven via `ActTimelinePlayer` and `HitstopController`, and verify every beat against the target-dummy sandbox (spring sway, hit-flash, debris) before game-loop integration.

## 4. SDF 3D-to-Pixel & Low-Poly Pixel Baking for Units/Mechs

For small/medium battlefield units, turrets, vehicles, and mechs where true multi-angle silhouette consistency and license-clean, zero-AI-slop craft matter (see [SDF 3D-to-Pixel units](references/sdf-pixel-units.md)):

- Author clean 3D SDF primitive assemblies (or Blender low-poly volumes) with pose/animation tables separated from geometry builders.
- Render with a **fixed orthographic camera and fixed directional light**, rotating the **model** (never the camera) for true multi-angle turns.
- Quantize shading per material to **5–9 hue-shifted stops** with **4x4 ordered dithering**.
- Run a dedicated pixel-art finishing pass: outer dark outline + lighter lit-side rim + inter-part dark occlusion seam + orphan 1px speck cleanup.
- Export a separate `Additive Light` pass, masking rear emissives behind the opaque hull before drawing front emitters.

## 5. 2D Analytic Geometric Normals, Metallic Masks & RGBA Semantic Data Maps

For 2D dynamic lighting and shader-driven water/terrain/occlusion (see [2D normals & semantic maps](references/2d-normals-and-semantic-maps.md)):

- **Ban diffuse-luminance Sobel normal hacks**: Albedo highlights and painted markings are not surface orientation, and bright cloth/skin is not metal.
- **Analytic volumes + optical-flow propagation**: Author 2D normals from geometric primitives (`ellipsoid`, `tube`, `plane`, `clip_polygon`) with an explicit `metallic` mask, propagate across animated frames via bidirectional optical flow with editable per-frame vector layers, and import as linear (non-sRGB) textures with `process/fix_alpha_border=false`, `Nearest` (pixel art), and `mipmaps/generate=false`.
- **Clay-first light verification**: Always inspect normal and metallic maps under a neutral Clay gray material + moving white light before enabling colored scene lights.
- **Explicit RGBA semantic data maps**: Decouple detail-reduced painted terrain/water art from spatial semantics by packing region/water mask (`R`), shore distance (`G`), artistic depth (`B`), and walkability (`A`)—plus companion waterfall/impact and foreground Y-ground occlusion masks—imported with `process/fix_alpha_border=false`.

## 6. `GeWuYou.GFramework.Godot.Vfx` Integration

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

## 7. `gl_compatibility` Shader & Layering Hygiene

Verify these invariants whenever writing or reviewing 2D Godot shaders and layers (see [craft checks](references/craft-checks.md)):

- **No double texture multiply**: In Godot 4 `canvas_item` `fragment()`, `COLOR` already contains `texture(TEXTURE, UV) * modulate`. Capture `varying vec4 v_modulate;` in `vertex() { v_modulate = COLOR; }`, sample `texture(TEXTURE, UV)` once, and apply `v_modulate` once.
- **Unmodulated alpha rim domain**: Compute silhouette rim edges strictly against raw `texture(TEXTURE, UV).a` vs neighbor texture alpha so node fade-outs never erase rim outlines.
- **Ascending `smoothstep` bounds**: Always call `smoothstep(low, high, x)` with `low < high` (invert via `1.0 - smoothstep(0.0, r, d)`) to avoid undefined cross-driver GLSL behavior.
- **Foreground vs ground Z-order split**: Place ground decals and terrain light pools behind entities (`ShowBehindParent = true` or lower layer), and place muzzle flashes, hit bursts, beams, and additive glows strictly above entities — never put foreground bursts on a `ShowBehindParent = true` node.
- **Y-Sort safety**: Do not force fixed `ZIndex` layers over Y-sorted entity trees unless explicitly intended as top-most HUD/telegraph overlays.
- **Mipmap discipline**: Enable `mipmaps/generate=true` on scaled world sprites/tiles to prevent downscale shimmer, while keeping `mipmaps/generate=false` on pixel-exact 9-slice UI panels and rig part atlases.

## 8. Verification Before Delivery

- Run the preview workbench and craft audit (`--all --audit`), inspect summary metrics, and verify zero hard failures (plus golden-frame hashes, Clay-light checks, and data-texture import invariants when applicable).
- Run the repository's full scoped check/acceptance command (build, unit tests, import, native smoke) and confirm zero new analyzer warnings, zero file-size regressions, and clean `gl_compatibility` Xvfb captures.
