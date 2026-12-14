# 2D Craft Audit Thresholds & `gl_compatibility` Checklist

Reference metrics for automated preview audits (`audit_vector_craft.py`) and 2D shader reviews.

## 1. Specimen PNG Quantitative Gates

Evaluate each isolated specimen rendered on a known solid neutral background (`backgroundRgb`, e.g., `#12161E` -> `(18, 22, 30)`). A pixel belongs to the foreground silhouette when its Euclidean RGB distance from `backgroundRgb` exceeds `14.0` (or `alpha > 16` on transparent exports).

| Metric | Hard Fail Threshold | Advisory Target | Failure Meaning |
| --- | --- | --- | --- |
| **Coverage** (`fg_pixels / total_pixels`) | `< 0.015` or `> 0.94` | `0.04 – 0.82` | Invisible draw / broken transform, or full-canvas flood |
| **Edge Margin** (min px to any canvas border) | `0 px` on unit/structure icons (exempt for full-span beams/auras) | `>= 4 px` | Geometry clipped by specimen viewport |
| **Background Contrast** (`mean_fg_luma - bg_luma` or `p85_fg_luma - bg_luma`) | `p85_delta < 0.08` | `p85_delta >= 0.18` | Silhouette merges into dark battlefield floor |
| **Luma Spread** (`p90_fg_luma - p10_fg_luma`) | `< 0.06` | `>= 0.18` | Flat single-value shape lacking structural shading |
| **Bright Accent Share** (fraction of foreground with `luma >= 0.72`) | `> 0.65` on non-VFX unit/structure specimens | `<= 0.35` (70/20/10 discipline) | Over-blown neon/white bloom washing out material hierarchy |

- VFX specimens (`category == "vfx"`) are exempted from the upper bright-accent share cap and edge-margin clip check when intentionally spanning the preview frame (e.g., beam or shockwave), while still requiring non-empty coverage and clear peak luminance contrast.

## 2. `gl_compatibility` 2D Rendering Checklist

1. **Fragment `COLOR` modulation**: Use `varying vec4 v_modulate;` initialized in `vertex() { v_modulate = COLOR; }`. Never write `texture(TEXTURE, UV) * COLOR` in `fragment()`.
2. **Smoothstep ordering**: Always ensure `edge0 < edge1` in `smoothstep(edge0, edge1, x)`.
3. **Additive glow**: Prefer `render_mode blend_add, unshaded;` on local glow meshes/particles over heavy full-screen 2D `WorldEnvironment` glow in `gl_compatibility` unless verified glitch-free under isolated Xvfb captures.
4. **Pooling & lifetime**: Keep `GodotVfxService` bound to `FeedbackDensityGovernor.Density` and `ReducedMotion`; cap concurrent bursts so dense combat preserves readable telegraphs and floating damage callouts.
5. **Mipmaps & aspect ratios**:
   - World sprites / terrain tiles: `mipmaps/generate=true`.
   - 9-slice UI panels & articulated rig part sheets: `mipmaps/generate=false`.
   - Non-square or cropped tile facades: draw with explicit source `Rect2` regions or aspect-preserving rects rather than squashing square textures into rectangular tiles.
6. **Layering & Y-Sort**:
   - Keep ground decals/light pools on a background layer (`ShowBehindParent = true` or lower tree order) and impact bursts/muzzle flashes/glows on a foreground layer above entities.
   - Do not assign fixed `ZIndex` values that override Y-sorted entity depth unless the layer is intentionally always-on-top (e.g., tactical telegraphs, floating numbers).
