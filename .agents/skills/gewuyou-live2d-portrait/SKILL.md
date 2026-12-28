---
name: gewuyou-live2d-portrait
description: Build zero-SDK 2D layered mesh live portraits (animated character stills, dialogue busts, comms portraits, gacha/card art) using native transparent batch layer decomposition, displacement-budgeted underlap painting, 3-round QA, and engine-agnostic portrait_rig.json validation.
---

# Zero-SDK 2D Layered Mesh Live Portrait

Produce smooth, loop-seamless 2D animated character portraits without proprietary rigging SDKs by pairing native transparent layer decomposition with lightweight vertex-mesh physics and deterministic rig auditing for Godot 4 / GFramework or web previewers.

## 1. Role Split & Red Lines

- **Image Model (Native Transparent Output)**: Uses Nano Banana 3 (or an equivalent native-RGBA image generator) to generate, split, and repaint 32-bit transparent PNG layers directly.
  - **Red line**: Never use chroma keying (`#00FF00` / `#FF00FF`), background-removal matting scripts, or manual pixel-inpainting code on portrait layers.
- **Agent (Planner, Rig Author & Auditor)**:
  - Authors `layer_plan.json` and `portrait_rig.json`, computes per-layer `underlapPx` displacement budgets, configures physics deformation modes (`rigid`, `linear`, `strand_flow`, `spline_flow`, `chestBounce`, `blink`), runs automated rig audits, and maintains 3-round QA review logs.
  - Respects read-only, preview-only, and commit-boundary limits; never commits or pushes unauthorized changes.
- **User (Art Director & Final Sign-Off)**:
  - Selects and freezes the master illustration (`master_ref.png`), approves silhouette/character identity, and signs off Round 3 visual polish at target UI scale.

## 2. Batch Decomposition Workflow

Keep total non-background part layers `<= 24` (excluding an optional opaque background layer) so draw calls, memory, and occlusion reasoning stay bounded. See [layer planning](references/layer-planning.md) for the full split taxonomy, sandwich ordering, and schema.

1. **Freeze the Master Reference**: Lock an unedited `master_ref.png` before requesting any layer extraction. Every layer prompt references `master_ref.png` as the canonical geometry, palette, and lighting anchor.
2. **Plan Before Generating**: Author `layer_plan.json` using the structured per-layer fields:
   - `part`: semantic layer id and visual scope.
   - `remove`: upper occluders to erase cleanly from this layer.
   - `fillUnder`: occluded regions that must be painted underneath removed occluders.
   - `underlapPx`: explicit pixel extension budget (`>= maxDisp * 1.5` of the fastest moving upper occluder).
   - `dropShadowsOf`: upper layers whose cast shadows must be stripped from this lower layer so static orphan shadows never linger when the caster sways.
   - `translucent`: boolean marking veils, ribbons, or gossamer fabrics that preserve native semi-transparent alpha without solid tint fill.
   - `references`: ordered image refs (`master_ref.png` plus any sibling layer needed for edge continuity).
   - `styleLock`: concise line-weight, cel/painterly shading, and palette constraints.
3. **Whole-Object Prompting Invariant**:
   - Always instruct the model to **draw the whole intact object behind its occluders**—never cut or trim a lower layer along an upper occluder's silhouette.
   - Never include `checkerboard`, `green screen`, `solid background`, or `white background` in layer prompts; request native transparent RGBA directly.
4. **Layered Batch Generation & Repaint**:
   - Generate from back to front (or in independent occlusion groups), validating each layer's native alpha and underlap before moving to dependent foreground pieces.

## 3. Physics Motion Hierarchy & Deformation Modes

Follow the core motion principle **"anchor the core, animate the edges"** (*稳主体、动边缘*): keep the face, eyes, torso silhouette, and weapon grip grounded while driving secondary motion in hair tips, ribbons, veils, skirts, and blink overlays. See [motion & pitfalls](references/motion-and-pitfalls.md) for parameter ranges and the 18-pitfall failure catalog.

- **Rhythm Separation & Seamless Loops**:
  - Every periodic parameter (`periodMult` in `sway`, `motion`, `chestBounce`, `pulse`, `parentPivot`) MUST be a positive integer so the animation loops seamlessly at `t = 0.0` and `t = 1.0`.
  - Layer rhythms by visual mass: breathing `1`, large back hair / cape `1–2`, fine hair tips / ribbons `2–3`, emissive glow pulse `2–3`.
- **Four Deformation Modes**:
  - `strand_flow`: Multi-strand harmonic traveling waves for wide back hair, veils, and broad capes; uses `strandSpread` and `irregularity` to prevent unison block swaying.
  - `spline_flow`: Traveling curve wave for U-bent ponytails, twintails, and long ribbons. Must obey the fold-stability invariant `amplitude * 2*pi * waveFreq < 0.30`.
  - `linear`: Clean single-axis sway from a pinned root for vertical bangs, side locks, tassels, and short ribbons.
  - `rigid`: Zero internal mesh deformation (`amplitude == 0`); supports small pivot rotation (`pendulumDeg`) for head, blink, torso, weapons, crowns, and hard-surface accessories.
- **Surgical Blink (`kind: "blink"`)**:
  - Restrict the blink overlay tightly to `eyeEllipses` below the eyebrows (never redraw the whole face or brows).
  - Lock `sway.mode = "rigid"`, `amplitude = 0`, `blinkDurationSec` in `[0.08, 0.30]`, and match the target `head` layer's `pin` root `(x0, y0)`, `pendulumDeg`, `phaseOffset`, `periodMult`, and `parentPivot`.
- **Isolated Chest Breath (`chestBounce`)**:
  - Use a tight local Gaussian around the sternum/chest (`rx <= 0.040`, `ry <= 0.038`) with `breathSwell == 0` so breathing motion never leaks into shoulders, collarbones, or upper-arm seams (`< 0.2px` displacement at protected shoulder points).

## 4. 3-Round QA Gate

Every portrait must pass all three rounds in order before engine integration or handoff:

1. **Round 1 — Static Layer Integrity**:
   - Recomposite all static layers at rest and verify low composite MAE against `master_ref.png`.
   - Confirm native 32-bit RGBA alpha (zero S1 opaque black-core artifacts, zero matte halos, preserved translucent alpha on veils).
   - Audit S1–S3 and S5 structural integrity: intact anatomy behind removed occluders, no S4 cut-along-occluder rims/holes, no static orphan drop shadows, and sufficient `fillUnder` coverage.
   - Visually inspect every layer and the full stack over **both** a checkerboard background and a pure-white background.
2. **Round 2 — Dynamic Mesh & Motion Audit (via GForge)**:
   - Run the pure-Go rig auditor in **GForge** (CLI-first `gforge portrait` / `gforge observe --domain portrait --json`, lean 6-tool MCP Core Facade `gf_audit`/`gf_inbox`/`gf_feedback`/`gf_deliver` with optional `--profile portrait`):
     ```bash
     gforge portrait audit <portrait_rig.json-or-rig-id> \
       [--workspace <slug>] [--phases 12] [--grid 12] [--json]
     ```
     Inspect animated layer meshes, observed cel-strip portraits, underlap clearance rings, eye blink ellipses, and protected shoulder points live in GForge Studio `Portrait Lab` (`/w/<slug>/portraits`) and read structured review notes via `gforge review inbox --domain portrait --json` (with pluggable `--review-store` / `--preview-store` URIs).
   - **Hard Gates (exit `1` on any failure)**:
     - **Gate A (Mesh Fold & Stretch)**: Zero flipped triangles (`signed_area > 0`) across all 12 phases, all mesh edge stretch ratios within `[0.65, 1.35]`, and `spline_flow` satisfies `amplitude * 2*pi * waveFreq < 0.30`.
     - **Gate B (Seamless Loop)**: Every `periodMult` is a positive integer (`>= 1`) and `eval(phase=0.0)` matches `eval(phase=1.0)` within `1e-5`.
     - **Gate C (Blink Lock)**: Every `blink` layer is `rigid` (`amplitude == 0`), declares valid `eyeEllipses` and `blinkDurationSec` (`0.08..0.30`), and shares exact pin root, pendulum, phase, period, and `parentPivot` with its `head` layer.
     - **Gate F (Chest Breath Isolation)**: `breathSwell == 0`, `rx <= 0.040`, `ry <= 0.038`, and max pixel displacement at every `qa.protectedPoints` entry is `< 0.2px`.
     - **Gate U (Underlap Budget)**: Every lower layer declaring `occludedBy` satisfies `underlapPx >= max(maxDispPx(upper)) * 1.5`.
     - **Gate S6 (Accessory Host Parity)**: Every `{accessory, host}` pair in `qa.accessoryPairs` matches exactly on `pin` root `(x0, y0)`, `pendulumDeg`, `phaseOffset`, `periodMult`, and `parentPivot`.
   - **Advisory Gate G**: Flags non-blocking stability warnings (enabled camera sway, `floatEnabled` on `body`/`head`/`weapon`, `head` `pendulumDeg > 1.5`, or `> 24` part layers).
3. **Round 3 — Visual Art Sign-Off**:
   - Score the live preview on a **9-dimension 1–5 scorecard** (all 9 dimensions must score `>= 4` for sign-off):
     1. Identity & master fidelity (verify via hold-to-compare against static `master_ref.png`)
     2. Anchor stability (face, torso, grip stay grounded)
     3. Silhouette & seam cleanliness (zero cracks, rims, or orphan shadows)
     4. Hair & cloth flow naturalness (organic tip follow-through, no rubber-band stretching)
     5. Rhythm hierarchy & loop seamlessness (zero pop at loop wrap)
     6. Blink precision & expression naturalness
     7. Breath subtlety & shoulder isolation
     8. Translucent & emissive material fidelity
     9. Readability at target small UI scale (dialogue box / card / portrait frame)
   - Record all three round outcomes and any fixes in the task review log before integration.
