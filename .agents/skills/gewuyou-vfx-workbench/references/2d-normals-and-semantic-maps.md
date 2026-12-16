# 2D Analytic Geometric Normals, Metallic Masks & RGBA Semantic Data Maps

Product-neutral reference for physically coherent 2D lighting (analytic normals + metallic masks) and shader-driven 2D water/terrain/occlusion (explicit RGBA semantic data maps). Conceptual references: MIT `h3-character-studio/docs/runbooks/04-normals.md` & `pixel-art-water-vfx-demo/docs/water-vfx-design.md`.

---

## Part 1 — Analytic 2D Geometric Normals & Metallic Masks

### 1. Why Diffuse-Luminance Sobel Hacks Fail

- **Albedo is not height or curvature**: Deriving normals from painted sprite brightness (`Sobel(luma)`) treats dark belts, eyebrows, painted highlights, and color stripes as physical trenches or ridges, causing noisy, flickering, or inverted specular response when lights move.
- **Brightness is not metal**: Bright cloth, skin, or bone has high diffuse luminance yet near-zero metallic specular response; dark gunmetal or shadowed plate armor can be dark in diffuse yet strongly metallic. Always author an explicit **`metallic` mask** rather than thresholding diffuse brightness.

### 2. Analytic Primitive Authoring & Optical-Flow Propagation

1. **Author geometric volumes in 2D sprite space**:
   - Build normals from clean analytic shapes:
     - `ellipsoid`: rounded heads, torsos, shoulder pauldrons, domes.
     - `tube`: cylindrical arms, legs, weapon barrels, pipes, rolled cape edges.
     - `plane`: flat shields, armor plates, faceted blades, crisp architectural panels.
   - Evaluate primitives in explicit **back-to-front draw order**, clipped by `clip_polygon` masks so each body part writes normals strictly inside its own silhouette region without spilling over neighbors.
   - Assign an explicit `metallic` value (or grayscale mask texture) per primitive/layer.
2. **Propagate across animated frames without losing editability**:
   - Author full analytic rigs on key poses, then propagate primitive transforms and clip polygons across intermediate frames via **bidirectional optical-flow propagation** (forward + backward blending weighted by frame distance and confidence).
   - Preserve editable **per-frame vector layers** so limb crossovers, occlusions, and smear frames can be fixed cleanly before rasterizing final normal/metallic textures.

### 3. Avoiding "Passes Unit-Vector Checks Yet Looks Flat or Puffy"

Passing `length(N) == 1.0` only proves numerical validity—it does not guarantee good lighting craft:

- **Eliminate flat-normal fallback regions**: Never leave unauthored clothing folds, cloaks, or gaps defaulting to flat `(0, 0, 1)`; under a moving light those patches read as dead cardboard cutouts next to sculpted limbs.
- **Avoid uniform normal scaling that inflates large ellipsoids into balloons**: Applying the same aggressive XY curvature slope to large torsos/heads as to narrow tubes makes big volumes look like inflated rubber balloons. Dampen XY tilt / boost Z-bias on broad surfaces so lighting transitions feel solid and tailored.
- **Carve orientation separation between adjacent parts**: Give neighboring limbs, sleeves, belts, and armor folds deliberately distinct surface tilt biases so a directional light separates overlapping forms instead of merging them into one continuous blob.
- **Mandatory Clay + moving white light verification**:
  - Before testing colored biome, torch, or spell lights, inspect the sprite with a neutral **Clay gray** albedo (`#808080`) under a fixed and orbiting **pure-white** light.
  - Confirm crisp terminator placement, clean limb separation, realistic metal vs matte contrast, and zero popping between animation frames before enabling diffuse color and scene lighting.

### 4. Normal & Metallic Texture Import Hygiene

- Encode tangent-space normals linearly (`0.5 * N + 0.5`), verifying green-channel Y-orientation against the engine/shader convention.
- Import normal and metallic textures as **linear (non-sRGB)**, `Nearest` filtering (for pixel art), `mipmaps/generate=false`, and `process/fix_alpha_border=false`.
- **Never** apply color palette quantization, hue-shifting, or ordered dithering to normal maps.

---

## Part 2 — Explicit RGBA Semantic Data Maps for 2D Shaders

### 1. Decouple Base Art from Spatial Semantics

Keep painted terrain and water base textures detail-reduced (no baked animated ripples, shoreline foam, or static specular streaks). Drive dynamic 2D surface shaders, shore foam, caustics, reflections, wading depth, and foreground occlusion from explicit data textures rather than fragile RGB color-keying on painted art.

### 2. Primary RGBA Semantic Channel Packing

Pack core water/terrain spatial fields into one aligned RGBA data texture:

| Channel | Semantic Meaning | Typical Shader / Gameplay Use |
| --- | --- | --- |
| **`R`** | **Region / Water mask** | Binary or crisp region tag (`0` = land, `1` = water/fluid, or discrete surface IDs) gating water/reflection passes. |
| **`G`** | **Euclidean distance-to-shore field** | Normalized distance to the nearest shore pixel; drives animated shore foam bands, wave damping, and ripple reflection. |
| **`B`** | **Fitted artistic depth (`0..1`)** | Author-fitted depth curve decoupled from pure shore distance; drives shallow-to-deep color absorption, caustic fade, and submerged leg tinting. |
| **`A`** | **Walkability / wading mask** | Pixel-aligned navigable / wadeable vs deep impassable mask so visual shore and traversal/wading feedback never diverge. |

### 3. Companion Semantic Masks

When scenes include vertical cascades or overhanging foreground geometry, add dedicated companion masks using the same pixel grid:

- **Waterfall & impact-foam mask**: Marks vertical falling sheets, plunge-pool impact zones, and flow-direction weight so shaders scroll vertical streaks and emit radial plunge foam accurately.
- **Foreground Y-ground occlusion height map**: Encodes the ground-contact Y baseline (or occlusion height threshold) of overhanging banks, arches, bridge rails, and foliage so passing or wading entities clip cleanly behind foreground rims without hand-splitting every prop into dozens of sub-sprites.

### 4. Strict Godot Import Settings for Data Maps

Every semantic RGBA data map and companion mask **MUST** enforce:

- `process/fix_alpha_border=false` — **mandatory**; Godot's default alpha-border fix smears neighbor RGB colors into `alpha == 0` pixels and corrupts `R/G/B` distance, depth, and region values.
- **Linear (non-sRGB)** color space (no gamma decode warping continuous depth/distance curves).
- **`Nearest` filtering** (prevent bilinear bleeding across categorical region/walkability boundaries).
- **`mipmaps/generate=false`** and lossless/uncompressed storage (avoid block-compression cross-channel bleed between `R`, `G`, `B`, and `A`).

### 5. Explicit 2D Draw-Order Layering Stack

Keep the scene layering order explicit and deterministic so reflections, shadows, submerged limbs, and foreground rims never fight:

1. **Base terrain / riverbed art** (detail-reduced painted ground & submerged bed).
2. **Dynamic surface pass** (water shader sampling the RGBA semantic map for depth tint, caustics, distortion, and shore foam).
3. **Waterfall & surface decals** (vertical cascades, plunge-pool foam, floating petals/debris).
4. **Reflection pass** (inverted entity/prop reflections masked by `R` water region and perturbed by surface ripples).
5. **Ground shadow pass** (contact shadows attenuated/tinted over water vs solid ground).
6. **Entities & submerged/wading entities** (Y-sorted; clip or depth-tint lower legs using `R`/`B` + wading depth).
7. **Foreground occlusion pass** (overhanging banks, arches, rails, canopy gated by the foreground Y-ground occlusion map).
8. **HUD & tactical overlays** (telegraphs, health bars, floating damage callouts).
