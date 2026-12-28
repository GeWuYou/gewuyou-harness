---
name: gewuyou-game-ui-craft
description: Design, bake, and audit anti-template 2D/HD-2D game UI with deterministic 4x-supersampled procedural 9-slice chrome, a 3-role typography stack, sculpted vector icons, UIB001-UIB005 border/scroll safety gates, and interactive visual tuning workbench UX.
---

# Deterministic Game UI Craft

Build, upgrade, and audit game UI chrome, typography, and visual tuning workbenches for 2D/HD-2D games (with first-class Godot 4 rules) using deterministic procedural materials, explicit typographic hierarchy, and automated pixel/layout safety gates.

## 1. Anti-Template Craft Contract

Reject generic dashboard templates and noisy AI-generated frames before writing layout code:

- **Never generate 9-slice UI frames with raw AI image generation.** Raw image generation introduces asymmetric corners, non-tileable stretch bands, off-axis bevel lighting, and soft muddy alpha edges that break under 9-slice stretching.
- **Ban generic cool blue-slate flat `StyleBoxFlat` border stacks.** Do not default to uniform `#1E293B` boxes wrapped in 1px cyan/blue outlines.
- **Establish depth through recessed dark inner wells vs elevated top-lit bevel plates.** Separate interactive controls, content containers, and modals via value hierarchy, directional top-lit chamfers, and physical material contrast rather than stacking 1px glowing outlines or neon border soup.
- Follow the hue-shifted ramp rules, 70/20/10 contrast budget, and Godot 4 theme architecture in [palette & surface craft](references/palette-and-surface.md).

## 2. Deterministic 4x-Supersampled 9-Slice Chrome Pipeline

Bake every structural UI chrome texture deterministically via **GForge** (CLI-first `gforge ui` / `gforge observe --domain uichrome --json`, lean 6-tool MCP Core Facade `gf_context`/`gf_inbox`/`gf_feedback`/`gf_audit`/`gf_deliver`/`gf_schema` with optional `--profile uichrome`, or GForge Studio `UI Chrome Lab` at `http://127.0.0.1:4173/w/<slug>/ui-chrome`) so corners, bevels, and stretch bands remain mathematically symmetric and reproducible:

1. **Render at 4x supersampled resolution** (`W*4 × H*4`) in exact `0..W*4-1` / `0..H*4-1` pixel coordinates, then downsample with `LANCZOS` to exact `1:1` logical pixels.
2. **Compose layered physical surface cues** on each baked plate:
   - Subtle deterministic micro-grain (seeded noise, bounded amplitude so stretch centers stay clean).
   - Directional vertical tonal gradient (warmer/lighter upper catch-light, cooler/darker lower weight).
   - Top-lit chamfered bevels (crisp upper specular lip, controlled side transition, grounded lower edge that remains legible against the parent backdrop).
   - Symmetric 4-edge closure across all four outer boundaries.
3. **Disable mipmaps on UI chrome imports**: set `mipmaps/generate=false` (and crisp texture filtering appropriate to the target pixel scale) on all 9-slice panels, wells, buttons, tabs, rarity cards, and input slots so thin 1px bevel lips never blur or vanish at native scale.
4. **Enforce strict interactive state parity (`normal` / `hover` / `pressed` / `disabled`)**:
   - Keep `texture_margin_*` and `content_margin_*` identical across all four states of a control so hovering, pressing, or disabling never causes layout jitter or text reflow.
   - Never reuse a recessed-well background chrome as an interactive button's `normal` state; interactive buttons must read as elevated/pressable surfaces, while recessed wells belong to input slots, stat trays, and scroll viewports.

## 3. 3-Role Typography & Vector Glyph Discipline

Bind every text element to one of three explicit semantic font roles rather than scaling a single default sans font:

| Role | Responsibility | Craft Requirements |
| :--- | :--- | :--- |
| **Display** | Screen headers, modal titles, chapter banners | Engraved/serif or distinct characterful display face; tracked cleanly with restrained drop shadow or bevel tint |
| **Tabular / Condensed** | HUD counters, cooldown timers, prices, stat tables | Strict tabular numerals (`tnum`) / monospace metrics so ticking numbers produce **zero horizontal digit jitter** |
| **Body Sans** | Descriptions, tooltips, dialogue, multi-line labels | High x-height legibility at small logical sizes with explicit CJK/multilingual fallback chain |

Enforce these engine and iconography invariants:

- **Godot 4 single-layer `FontVariation` rule**: Always attach `FontVariation` directly onto a variable `FontFile` (`base_font = <FontFile>`, `variation_opentype = { wght = ... }`). **Never nest a `FontVariation` inside another `FontVariation`** — Godot 4 resets OpenType `wght` axes back to `400` on nested variations.
- **Ban raw Unicode geometric stand-ins and color emojis in game chrome**: Do not use `◆`, `◈`, `❖`, `★`, `●`, `○`, or OS color emojis as currency icons, rarity pips, lock badges, or action glyphs. Replace them with sculpted vector/SVG or pixel-aligned theme icons tinted through the palette ramp.

## 4. UI Border & Scroll Safety Gates (`UIB001–UIB005`)

Run these five gates whenever adding or modifying 9-slice textures, theme styles, scrollable views, or programmatic overlays:

| Gate | Invariant | Verification |
| :--- | :--- | :--- |
| **UIB001** | **4-Edge Visibility & Symmetry**: Outer 2px strips across the `25%..75%` midpoint band are visibly distinct from the surface background on all 4 edges, left/right edges are mirror-symmetric in `0..w-1` / `0..h-1` coordinates, and top/bottom edges maintain `>= 90%` opaque closure. | Run `gforge ui audit` (CLI / MCP `gf_ui_audit`) |
| **UIB002** | **Theme State Margin Parity**: Every interactive control (`Button`, `TabBar`, `CheckBox`, `LineEdit`, etc.) uses identical `content_margin_*` and `texture_margin_*` across `normal`, `hover`, `pressed`, and `disabled` states. | Inspect theme `.tres` / `gforge ui audit` |
| **UIB003** | **Complete Border Contrast Closure**: No pitch-black vanished top/bottom edges blending into dark backdrops and no half-pixel clipped seams along straight borders. | Run `gforge ui audit` + Studio 5-backdrop check |
| **UIB004** | **ScrollContainer Safe-Margin Padding**: Wrap every `ScrollContainer` content child in a `MarginContainer` (or equivalent padding) with `margin_right >= 6` and `margin_left / top / bottom >= 1` so vertical scrollbars and clip rects never slice off right or top borders. | Audit all `ScrollContainer` scenes/builders |
| **UIB005** | **Minimum Size & Overlay Preset Safety**: Every 9-slice control enforces `custom_minimum_size.x >= texture_margin_left + texture_margin_right` and `.y >= texture_margin_top + texture_margin_bottom` (with texture dimensions strictly exceeding margin sums). Programmatic fullscreen overlays and modals must call `SetAnchorsAndOffsetsPreset(...)` — **never** bare `SetAnchorsPreset(...)`, which leaves stale offsets and clips edges. | Run `gforge ui audit --margins L,T,R,B` + code review |

Example GForge audit & export invocations:

```bash
# Standalone PNG or directory UIB001/UIB003/UIB005 audit
gforge ui audit path/to/ui_chrome_dir \
  --bg-rgb 21,23,28 \
  --symmetry-tol 8 \
  --min-edge-delta 8.0 \
  --margins 12,12,12,12 --json

# Workspace 4x 9-slice bake, palette-linked ramp, Godot .tres export, and Studio delivery link
gforge ui sample --workspace <slug> --id hud-chrome --palette-id <palette-id> --biome-id <biome-id> --json
gforge ui export hud-chrome --workspace <slug> --targets png,godot --deliver --json
gforge review inbox --workspace <slug> --domain uichrome --json
```

## 5. Interactive Visual Workbench UX

When building in-engine or standalone parameter-tuning workbenches (UI chrome, shaders, lighting, portraits, or sprite previews), standardize operator ergonomics instead of shipping ad-hoc slider walls:

- **A/B Snapshots & Baseline Diff**: Support instant snapshot slots (`1` / `2` / `Tab`) plus hold-to-compare against the unmodified original (`C`).
- **Backdrop Switcher**: Toggle live preview backdrops across in-scene, dark matte, pure white, and alpha checkerboard to expose bright halos, dark fringes, and vanished outer edges on sight.
- **Per-Layer Isolation & Debug Views**: Provide one-click channel/layer isolation (Albedo, Clay Gray, Normal, Metallic, Weight Heat) and chrome hide (`H`) so artists inspect pure craft without HUD clutter.
- **Diff-from-Default Export**: Export only parameters diverging from defaults so tuned presets remain compact, reviewable, and merge-friendly.

See [workbench UX](references/workbench-ux.md) for the complete layout geometry, hotkey contract, and debug-view architecture.
