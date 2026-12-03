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

## Common Generation Failure Modes to Reject & Regenerate

1. Visible gray/black grid borders or dashed dividers inside the `#00FF00` background.
2. Text labels ("IDLE", "WALK", "1", "2") rendered into margins.
3. Diagonal 3/4 isometric perspective instead of strict 2D side-view facing right, or unit facing left.
4. **Death trajectory flip / pose teleportation**: kneeling forward in Frame 2 then falling backward in Frame 3 then teleporting face-down head-right in Frame 4.
5. **Weapon / anatomy mutation**: swapping a melee blade/repair wand/mortar for a generic rifle in Attack, disappearing weapons mid-death, or a legless hovering unit suddenly growing legs in Row 4.
6. Missing glowing `#00F0FF` accents (<10% silhouette) or multi-colored orange/red lights that clash with faction recoloring.
7. Frame-to-frame scale drift (e.g., Row 3 shrinking to half size) or limbs/muzzle flashes clipped across adjacent cells.

## Per-Asset Plausibility Audit Table (Fill Out Before Integration)

| Asset | Idle | Walk / Move | Attack (Weapon Match) | Death Physics (Continuous) | Anatomy & Details | Edges / Transparent RGBA | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `<asset_id>` | `PASS/FAIL` | `PASS/FAIL` | `PASS/FAIL` | `PASS/FAIL` | `PASS/FAIL` | `PASS/FAIL` | `PASS/REJECT` |

