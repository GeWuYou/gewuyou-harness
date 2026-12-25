# Prompt Recipes for 2D Chroma-Key Art Assets

Keep all prompts product-neutral and fill `{SUBJECT}`, `{SILHOUETTE_NOTES}`, and `{ANIMATION_NOTES}` from the target repository's style bible and entity catalog.

## Shared Style & Chroma-Key Constraints

- **Style Anchor Rule**: Freeze and audit anchor quality before fanning out; always pass a **single-frame isolated style swatch** (one sprite on the chroma background) instead of a multi-frame sprite sheet as reference for another unit so material/outlines transfer without cloning the reference sheet's poses or weapon.
- **Chroma-Key Color Selection**: Final engine assets are always clean 32-bit transparent RGBA PNGs (chroma-keyed + despilled + alpha-bled). Use flat uniform `#00FF00` (bright green) by default for dark/cyan/red/gold palettes, or switch to `--key-color magenta` (`#FF00FF`) when the subject contains green armor, foliage, or emerald energy effects.
- **Style**: Clean 2D tactical sci-fi / hard-surface mecha illustration with crisp dark outlines, matte dark gunmetal & obsidian armor (`#141923`–`#2B3648`), cool top-left metallic rim highlights, and high-contrast glowing electric cyan (`#00F0FF`) energy accents covering ~15%–25% of the silhouette so downstream engine hue-remapping distinguishes factions clearly.
- **Viewpoint**: Strict 2D orthographic side-view profile facing RIGHT (`+X`).
- **Background**: Flat uniform chroma-key bright green (`#00FF00`) background ONLY.
- **Hard Prohibitions**: NO grid lines, NO cell boxes or dividing lines, NO text, NO numbers, NO watermarks, NO drop shadows, NO ground plane/floor texture, NO long off-frame laser beams that cross cell boundaries.

## Recipe A: Static Structure / Prop (`sprite`)

- Use for buildings, static bases, fortifications, and ground relays.
- Require centered composition with at least 15% flat `#00FF00` margin on all four sides.
- Keep weapons/emitters aimed horizontally right (or clearly aligned with the engine's turret/muzzle anchor height) and ensure the bottom edge sits level for flat ground placement.

## Recipe B: 9-Slice UI Panel Frame (`nine-slice`)

- **Preference Note**: Deterministic procedural 9-slice baking (`$gewuyou-game-ui-craft`) is strongly preferred over raw AI image generation for UI chrome to avoid asymmetric neon border soup, uneven corner bevels, and inconsistent stroke weights. Use this raster recipe only when a project explicitly mandates painterly/organic frame art.
- Use for HUD docks, modal cards, and tactical containers (`1:1` square canvas).
- Require symmetric beveled dark gunmetal corners, thin `#00F0FF` neon inner/corner trim, an interior dark translucent or solid fill clean enough for bright text legibility, and at least 10% `#00FF00` green margin around the outer border.

## Recipe C: Grounded Unit `4×4` Sprite Sheet (`spritesheet`, `--anchor-mode foot`)

- Canvas: `1:1` square arranged in an invisible, unbordered `4×4` matrix with generous `#00FF00` gutters between every cell:
  - **Row 1 (4 frames)**: `Idle` — subtle breathing/armor stance or idle reactor pulse, facing right, holding the EXACT unit-specific weapon/tool.
  - **Row 2 (4 frames)**: `Walk / Advance` — keep torso/head centered steadily horizontally while executing a **strict 4-phase alternating bipedal stride** (or continuous wheel/tread rolling for vehicles), holding the same weapon consistently in every frame:
    - Frame 1 (Contact A): RIGHT leg stepping forward, LEFT leg extended back (wide stride).
    - Frame 2 (Passing A): Legs crossing closely together directly under the pelvis/torso.
    - Frame 3 (Contact B): **LEFT leg stepping forward, RIGHT leg extended back** (full opposite-leg stride).
    - Frame 4 (Passing B): Opposite leg crossing closely under the torso ready to loop into Frame 1.
    - Forbid half-stride open-open-close-close hops, frozen 3-of-4 stances, and weapon teleportation across Walk frames.
  - **Row 3 (4 frames)**: `Attack` — aim/recoil/fire cycle using the SAME weapon (do NOT swap tools for rifles), with compact bright `#00F0FF` cyan muzzle flash or energy discharge kept strictly inside the cell bounds.
  - **Row 4 (4 frames)**: `Death` — **strict single-direction continuous backward fall physics** (NO forward kneel followed by backward fall, NO sudden face-down flip):
    - Frame 1: Hit stagger tilting backward ~15° while still holding the same weapon.
    - Frame 2: Losing balance tipping backward ~45°–60° toward the left.
    - Frame 3: Striking the ground backward (head toward LEFT, feet toward RIGHT, facing skyward).
    - Frame 4: Lying flat on back face-up on the ground baseline (head LEFT, feet RIGHT, dimmed `#00F0FF` glow, detailed armor/weapon resting beside the body—NOT an empty dark silhouette blob).

## Recipe D: Hovering / Airborne Unit `4×4` Sprite Sheet (`spritesheet`, `--anchor-mode center`)

- Same invisible unbordered `4×4` layout on flat `#00FF00`:
  - **Row 1**: `Hover Idle` — balanced hovering posture, ventral/rear `#00F0FF` thruster or aura glow.
  - **Row 2**: `Cruise / Thrust` — ALL 4 frames keep consistent forward-pitched posture and active `#00F0FF` thruster plumes pulsing smoothly (forbid Frame-1 upright/thrusters-off pop).
  - **Row 3**: `Attack` — weapon pod discharge / psionic hand surge with compact cyan energy burst inside the cell.
  - **Row 4**: `Death` — **preserve exact body anatomy** (if legless/hovering robes, NEVER sprout humanoid legs or boots in collapse frames!): destabilized tilt -> mid-air overload breakup / halo fracture -> powered-down chassis/vestments collapsed flat on the ground.

## Recipe E: Single-Action 6/8-Frame Bipedal Walk Strip (`splice-row`, `8×1` / `6×1` Single Horizontal Strip Preferred -> Row 1)

Use when upgrading or fixing bipedal locomotion without regenerating verified `Idle / Attack / Death` rows:
- Pass a **single-frame isolated Idle swatch** as visual reference via file inspection ONLY; enforce exact helmet/armor/weapon/pack consistency facing RIGHT (`+X`) on flat uniform `#00FF00` background with zero grid lines, numbers, or shadows.
- **Prefer a single horizontal strip (`8×1` or `6×1` on ultrawide `21:9` / `16:9`) over stacked `4×2` rows** whenever possible, because stacked rows strongly bias image generators to duplicate Row 1 into Row 2 instead of executing true left/right leg alternation.
- **Mandatory Near-vs-Far Leg Value Separation**: Paint the **near (camera-side) leg** in brighter armor steel with crisp knee/shin rim highlights, and paint the **far (background-side) leg** in **~40% darker shadow slate** tucked behind the torso. Never swap near/far luminance frame-by-frame:
  - **First half-cycle (Frames 1–4)**: Near (bright) leg leads forward at Contact -> weight down -> Passing vertical -> pushes off behind.
  - **Second half-cycle (Frames 5–8)**: Far (dark) leg leads forward at Contact while near (bright) leg trails behind -> weight down -> Passing -> near (bright) leg swings cleanly forward in front into Frame 1.
- Splicing, hard gait gate & scrolling-ground preview:
  ```bash
  python3 scripts/process_art_asset.py splice-row \
    --base-sheet assets/units/{id}.png --strip walk_strip_raw.png \
    --output assets/units/{id}.png --row-index 1 --strip-cols 8 --strip-rows 1 \
    --gif-out scratch/{id}_preview.gif --audit-walk-gait
  python3 scripts/process_art_asset.py preview-walk-scroll \
    --sheet assets/units/{id}.png --output scratch/{id}_scroll.gif --fps 9 --render-height 64
  ```

## Recipe G: Seamless Tileable Terrain Material & Regional Map Plates

- **Seamless terrain tiles** (`512×512` `1:1`): Top-down orthographic matte surface texture (no perspective horizon, no drop-shadowed props, low-saturation dark value range `16%–36%` so bright faction units remain the highest-contrast layer, edge-to-edge seamless pattern).
- **Regional strategic map plates** (`16:9` high-res): Dark atmospheric tactical cartography / orthographic satellite relief illustration matching each campaign theatre's biome, keeping mid-low contrast so glowing route splines and node markers read effortlessly on top.

## Recipe F: Single-Action 6-Frame Melee / Strike Strip (`splice-row`, `3×2` Grid -> Row 2)

Use when melee weapons need clear forward reach past defensive shields or armor:
- Layout: **3 columns × 2 rows (`3×2`, 6 frames read left-to-right, top-to-bottom)**:
  1. `Windup`: Rear shoulder coiled back, weapon ignited/charged.
  2. `Anticipation`: Front foot planted forward, body leaning into strike with weapon drawn back.
  3. `Extended Strike`: Weapon extended far **in front of** any shield or lead shoulder (telescopic reach + sharp downward/forward tip).
  4. `Peak Impact Arc`: Full forward lunge with compact bright `#00F0FF` energy slash arc in front of the unit (inside cell margin).
  5. `Recoil Follow-Through`: Weapon sweeping through target zone with trailing sparks.
  6. `Guard Recovery`: Returning smoothly toward the balanced ready stance.
- Splice using `--row-index 2 --strip-cols 3 --strip-rows 2 --strip-scale-ref auto` so tall slash arcs do not shrink the character silhouette.

## Recipe H: Native Transparent Mode & Detail-Reduced Scene Plates

- **Native Transparent PNG Mode (Mode B — Preferred on Nano Banana 3 / transparent-capable backends)**:
  - Set `response_format: {"type": "image", "background": "transparent", "mime_type": "image/png"}` to produce native 32-bit RGBA without chroma-key spill on translucent fabrics, hair strands, glass, or soft rim glows.
  - **Strict Prompt Hygiene**: NEVER mention `checkerboard`, `green screen`, `solid background`, or `white background` anywhere in the prompt — **not even in negative phrasing** (e.g., avoid "no checkerboard", "no white background"), because mentioning those tokens triggers painted backdrop priors. Describe only the isolated subject, framing margin, lighting, and material palette.
  - Always follow native transparent export with `alpha_bleed` (`--bleed-px 2`) and `scripts/audit_layer_integrity.py` to guarantee clean alpha borders (S1/S2/S3/S5).
- **Detail-Reduced Scene Plates & Environments**:
  - Run a **3×3 exploration matrix** (`3 structural compositions × 3 lighting moods`) before locking the final plate direction; pick one structural winner and one lighting winner before high-resolution production.
  - Explicitly **strip pre-painted characters, standing NPCs, baked water reflections, floating particles, and high-frequency surface speckles** from the static plate. Keep planar surfaces clean and readable in the 70/20/10 value hierarchy so real-time engine shaders, reflection passes, and dynamic lighting own all motion without fighting baked-in paint noise.

## Recipe I: Action-Template Reskin, Two-Stage Anchor Handoff & Video-to-Spritesheet

Use these higher-leverage production routes before brute-forcing complex multi-row sprite sheets from scratch:

- **Action-Template Reskin & Two-Stage Handoff**:
  - Stage 1: Generate or reskin canonical base poses (`idle`, `walk_down`, `walk_up`, `walk_right`) against a fixed low-resolution action skeleton template (e.g., `64×64` or `128×128` cells) and audit proportions/identity first.
  - Stage 2: Extract verified single front/back/side anchor frames from Stage 1 and pass them as identity references for combat, directional diagonals, or death animations.
  - **Deterministic Mirroring**: Never spend extra generation calls drawing symmetric left-facing rows — synthesize them around the exact horizontal anchor pivot using:
    ```bash
    python3 scripts/process_art_asset.py mirror-row \
      --sheet assets/units/{id}.png --source-row 1 --target-name walk_left \
      --output assets/units/{id}.png
    ```
- **Video-to-Spritesheet (Complex Melee, Spells & Dynamic Cloth)**:
  - Drive a short isolated-background clip from a verified start frame (plus optional matching end frame for seamless loops), extract numbered candidate frames (`extract-video`), pick 6–8 crisp keyframes from `contact_sheet.png`, and pack them (`pack-frames --indices ...`) with optional chroma-keying and `spritefusion-pixel-snapper` quantization.
- **Interactive Offline Sign-Off (`export-workbench`)**:
  - Export a standalone single-file HTML inspector and WASD test sandbox (`topdown` or `sidescroller`) to verify backdrops, onion-skin foot alignment, per-frame X/Y nudges, and bad-frame exclusions before engine import:
    ```bash
    python3 scripts/process_art_asset.py export-workbench \
      --sheet assets/units/{id}.png --sandbox-mode topdown --output scratch/{id}_workbench.html
    ```

## Recipe J: Black/White Double-Background Physical Matting (`double-bg-matte`)

Use when a generator lacks native transparent RGBA output and translucent cloaks, hair strands, smoke, or soft glows suffer green/magenta chroma spill:

- Render the exact same locked composition once on pure black (`#000000`) and once on pure white (`#FFFFFF`).
- Recover exact per-pixel Alpha and unpremultiplied foreground RGB cleanly:
  ```bash
  python3 scripts/process_art_asset.py double-bg-matte \
    --black raw/{id}_black.png --white raw/{id}_white.png \
    --erode-passes 1 --bleed-px 2 --crop-tight --pad 4 \
    --output assets/sprites/{id}.png
  ```

## Common Generation Failure Modes to Reject & Regenerate

1. Visible gray/black grid borders or dashed dividers inside the `#00FF00` background.
2. Text labels ("IDLE", "WALK", "1", "2") rendered into margins.
3. Diagonal 3/4 isometric perspective instead of strict 2D side-view facing right, or unit facing left.
4. **Death trajectory flip / pose teleportation**: kneeling forward in Frame 2 then falling backward in Frame 3 then teleporting face-down head-right in Frame 4.
5. **Weapon / anatomy mutation**: swapping a melee blade/repair wand/mortar for a generic rifle in Attack, disappearing weapons mid-death, or a legless hovering unit suddenly growing legs in Row 4.
6. **Frozen-leg sliding walk**: failing `audit-walk` (`leg_span_range_px < 25` or `mean_adj_leg_diff < 0.40` or missing wide-narrow alternation).
7. Missing glowing `#00F0FF` accents (<10% silhouette) or multi-colored orange/red lights that clash with faction recoloring.
8. Frame-to-frame scale drift (e.g., Row 3 shrinking to half size) or limbs/muzzle flashes clipped across adjacent cells.

## Per-Asset Plausibility Audit Table (Fill Out Before Integration)

| Asset | Idle | Walk / Move (`audit-walk`) | Attack (Weapon Match & Reach) | Death Physics (Continuous) | Anatomy & Details | Edges / Transparent RGBA | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `<asset_id>` | `PASS/FAIL` | `PASS/FAIL` | `PASS/FAIL` | `PASS/FAIL` | `PASS/FAIL` | `PASS/FAIL` | `PASS/REJECT` |

