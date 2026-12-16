# Palette, Surface Craft & Godot 4 Theme Architecture

Practical material, color, and engine wiring guidelines for eliminating flat template UI in 2D and HD-2D games.

## 1. Hue-Shifted Material Ramp Construction

Never build UI shading ramps by mixing a base color toward pure black (`#000000`) or pure white (`#FFFFFF`). Linear brightness ramps produce muddy grays in shadows and chalky washed-out highlights.

Construct **5–9 tonal stops** per UI material with deliberate hue rotation:

- **Shadow direction (darker stops)**: Shift hue toward cool blue-violet / indigo and raise saturation slightly so dark wells feel deep rather than dead gray.
- **Midtone anchor**: Keep saturation restrained so large surfaces never compete with world gameplay or icons.
- **Highlight direction (lighter stops)**: Shift hue toward warm yellow / ivory / champagne and ease saturation smoothly on the highest specular edge.

### Reference 7-Stop Structural Ramp (Dark Matte Slate / Forged Metal)

| Stop | Role | Hue Shift | Target Luma | Usage |
| :--- | :--- | :--- | :--- | :--- |
| `0` | Deep recessed shadow | Coolest (+blue-violet) | `6%–9%` | Recessed slot floors, inner well cavities, drop occlusion |
| `1` | Primary panel body | Cool shadow | `11%–15%` | Main modal and HUD plate interiors |
| `2` | Elevated surface | Neutral-cool | `17%–22%` | Interactive button `normal` face, card body |
| `3` | Lower bevel / seam | Neutral | `24%–30%` | Grounded bottom border, hairline dividers (must clear `UIB001` delta over stop `0`/`1`) |
| `4` | Side bevel / trim | Warm-neutral | `34%–42%` | Left/right structural frames, hover lift |
| `5` | Upper bevel catch-light | Warm (+amber/ivory) | `48%–58%` | Top-lit chamfer lip, active tab crown |
| `6` | Specular crest | Warmest ivory | `66%–78%` | 1px micro-corner glint, focused border accent |

Apply the exact same cool-shadow to warm-highlight rule when building warm stone, parchment, oiled timber, or brushed bronze ramps: shadows always cool down relative to the midtone, and highlights always warm up.

## 2. 70 / 20 / 10 UI Surface Contrast Budget

Preserve gameplay readability by enforcing strict visual-area and luminance budgets across every screen:

- **70% — Low-Luma Background Plates (`< 25%` relative luminance)**:
  - Recessed trays, panel bodies, modal backdrops, and list viewports.
  - Provide calm negative space so typography and item silhouettes read effortlessly.
- **20% — Structural Trim (`25%–55%` luminance)**:
  - Metallic, stone, or wood bevel frames, header bars, section dividers, inactive tabs, and elevated button faces.
  - Defines hierarchy through physical elevation (top-lit plates vs sunken wells) instead of glowing outlines.
- **<= 10% — Bounded Semantic Accents**:
  - Primary confirm action, critical alert, resource delta, active selection indicator, or cooldown ready flash.
  - Keep accent chroma localized to small badges, top crowns, or focused affordances — never flood entire modal borders with saturated neon.

## 3. Rarity & Semantic Tier Cards Without Neon Glow Clutter

Distinguish rarity tiers (e.g., Common / Uncommon / Rare / Epic / Legendary) or semantic card categories through **architectural trim and material fidelity**, not bright additive boxes:

1. **Keep the card interior calm**: All tiers share a readable dark or parchment content well so text contrast never drops on high-tier cards.
2. **Escalate structural silhouette & trim**:
   - Low tiers: matte chamfered frame with minimal corner notch.
   - Mid tiers: brushed metallic trim with subtle hue-shifted bevel and a small sculpted top/corner crest.
   - High tiers: double-stepped architectural cornice, embossed corner filigree, and a bounded top-edge specular sheen.
3. **Reserve accent color for small high-signal zones**: Place tier hue on a 2–3px inlaid header bar, sculpted crest gem, and title tint rather than wrapping the entire card in a 10px outer glow.
4. **Verify silhouette + colorblind separation**: Pair hue with distinct corner geometry, crest shape, or explicit tier label so rarity remains distinguishable in grayscale.

## 4. Godot 4 `StyleBoxTexture`, Type Variations & Variable Fonts Checklist

### 9-Slice `StyleBoxTexture` Setup

- Bake textures at 4x resolution (`LANCZOS` downsampled to 1:1 logical pixels) and verify `.import` sets:
  - `mipmaps/generate=false`
  - `compress/mode=0` (Lossless) for crisp thin bevels and anti-banding gradients.
- Configure `StyleBoxTexture` explicitly:
  - Set `texture_margin_left`, `texture_margin_top`, `texture_margin_right`, `texture_margin_bottom` to exact integer logical pixels matching the baked corner/border band.
  - Set `axis_stretch_horizontal` and `axis_stretch_vertical` intentionally (`STRETCH` for smooth vertical gradients, `TILE_FIT` only for repeating engraved borders).
  - Keep `content_margin_*` and `texture_margin_*` **identical** across `normal`, `hover`, `pressed`, `disabled`, and `focus` (`UIB002`).
  - Never assign a recessed-well `StyleBoxTexture` to a clickable button's `normal` state; use elevated bevel chrome for `normal`/`hover`, a subtly inset/darkened plate for `pressed`, and desaturated reduced-contrast bevel chrome for `disabled`.

### `Theme` Type Variations

- Centralize all chrome inside a single authoritative `.tres` (or code-built `Theme` resource) using **Type Variations** (`PanelRecessed`, `PanelElevated`, `ButtonPrimary`, `ButtonGhost`, `LabelDisplay`, `LabelTabular`, `LabelBody`) instead of per-node `theme_override_*` sprawl.
- Restrict per-node overrides to truly dynamic runtime states (e.g., animated damage flash tint).

### Variable-Font Single-Layer `FontVariation` Rule

Godot 4 drops OpenType `wght` (and related variation axes) back to `400` whenever a `FontVariation` wraps another `FontVariation` as its `base_font`.

**Correct (single-layer over variable `FontFile`):**

```gdscript
# Direct child of variable FontFile -> preserves wght cleanly
var font_bold := FontVariation.new()
font_bold.base_font = preload("res://assets/fonts/Inter-Variable.ttf")
font_bold.variation_opentype = { &"wght": 700 }
```

**Incorrect (nested `FontVariation` — resets `wght` to `400`):**

```gdscript
# DO NOT DO THIS: nesting FontVariation breaks variation_opentype
var font_nested := FontVariation.new()
font_nested.base_font = font_bold  # <-- resets wght to 400!
font_nested.spacing_glyph = 1
```

Checklist for every typography role:

- [ ] Every `FontVariation.base_font` points directly to a `FontFile` (never another `FontVariation`).
- [ ] CJK/symbol fallback fonts are attached on the base `FontFile.fallbacks` array (or shared consistently per role) so mixed-script strings never shift baseline unexpectedly.
- [ ] Tabular HUD numbers enable `opentype_features = { &"tnum": 1 }` (or use a dedicated mono-metric numeric face) and are verified with rapidly changing values (`0000` -> `1111` -> `8888`) for zero horizontal jitter.
- [ ] Zero raw Unicode geometric placeholders (`◆`, `◈`, `❖`, `★`, `●`, `○`) or OS color emojis remain in production HUD/menu labels where sculpted vector/theme icons belong.
