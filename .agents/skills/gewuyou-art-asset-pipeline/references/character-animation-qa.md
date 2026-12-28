# Character Animation QA Rubric (100-Point Gate)

Use this product-neutral scoring rubric (conceptual reference informed by MIT-licensed `h3-character-studio` character animation QA principles) to evaluate every animated character loop before engine integration.

> **Core Rule**: **Technical metric pass != visual sign-off.** Automated audits (`gforge sprite audit-walk`, `gforge sprite audit-layers`) catch mechanical drift and alpha defects, but final sign-off ALWAYS requires inspecting the live animated loop (in GForge Studio `Sprite Sandbox` scrolling-ground / WASD preview) at actual in-game target resolution.

## 1. Hard-Fail Vetoes (Immediate Reject Regardless of Score)

Any single veto below triggers an automatic **REJECT** (`0` tolerance; regenerate before integration):

1. **Orientation / Perspective Collapse**: Facing direction drifts mid-cycle, or a 3/4 view collapses into a flat side profile, front view, or rear view on one or more frames.
2. **Broken Locomotion Physics**:
   - **Ipsilateral limb sync** (same-side arm and leg swinging forward together like a robot/pacifier march instead of natural contralateral counter-swing).
   - **Both-feet-airborne walk** (a walk cycle introducing a flight phase where both feet leave the ground simultaneously; flight phases belong exclusively to a Run cycle).
   - **Frozen-leg ice-skating** (character slides over the ground without full stance/passing/contact alternation).
3. **Identity / Anatomy Mutation**: Face/helmet features morph, outfit/armor accessories vanish or swap sides, signature weapon mutates mid-action, or limb/finger counts change across frames.

## 2. 100-Point 7-Dimension Scoring Rubric

**Passing Threshold**: Total score **`>= 90 / 100`** AND **`0` hard-fail vetoes**.

| # | Dimension | Max Pts | Evaluation Criteria |
| --- | --- | --- | --- |
| 1 | **Orientation Lock** | **20** | Camera angle, facing vector, shoulder/hip plane, and 3/4 or side projection remain locked across every frame of the loop without subtle yaw wobble. |
| 2 | **Gait / Mechanics** | **25** | Authentic weight transfer, knee/ankle articulation, ground contact timing, contralateral arm/leg counter-swing, and physically distinct phase silhouettes (`Contact -> Down -> Passing -> Up`). |
| 3 | **Torso Stability** | **15** | Pelvis/chest horizontal center of mass stays anchored (`torso_jitter_px <= 3.0`), vertical head bob stays natural and bounded (`head_bob_range_px <= 10.0` at normalized height), with zero erratic vertical snapping. |
| 4 | **Character Consistency** | **15** | Proportions, head-to-body ratio, costume trim, palette values, near-vs-far limb value separation, and held weapon/prop geometry stay invariant across all frames. |
| 5 | **Loop Seam** | **10** | Transition from last frame back to Frame 1 has matching stride velocity, limb momentum, cloth/hair phase, and zero hitch, freeze-frame duplicate, or pop. |
| 6 | **Framing & Cleanliness** | **10** | Zero clipped extremities or weapons at cell edges, consistent foot baseline alignment, clean 32-bit alpha passing `gforge sprite audit-layers` (S1/S2/S3 pass, S5 bled), and zero background spill or gutter artifacts. |
| 7 | **Target-Pixel Readability** | **5** | Silhouette, facing read, limb separation, and focal accent remain unmistakable when viewed at real gameplay render heights (**64px / 128px / 256px**), with no muddy high-frequency shimmer. |

## 3. Dedicated Action-Specific Checks

### Idle
- Subtle breathing cycle (chest/shoulders rise and settle smoothly) and secondary micro-motion (cloak hem, hair tip, emitter pulse).
- Feet remain firmly planted on the exact ground baseline with zero lateral foot creep or involuntary stepping.
- Holds the exact signature weapon/prop in the canonical ready stance matching Walk/Attack entry frames.

### Quiet Walk
- Grounded bipedal locomotion: **at least one foot stays in contact with the ground on every frame** (never both feet airborne).
- Clear 2-step alternating cycle (`Near-leg lead -> Passing -> Far-leg lead -> Passing`), maintaining consistent near-vs-far limb value separation (no frame-by-frame luminance strobing).
- Smooth, modest vertical arc (lowest at Down, highest at Passing) and relaxed contralateral arm swing; passes `gforge sprite audit-walk` AND reads cleanly in GForge Studio `Sprite Sandbox` scrolling-ground mode.

### Run
- Distinct forward torso lean (`~10°–20°`) sustained consistently across the entire loop.
- Deeper knee drive, sharper arm pump, and a brief, rhythmic **flight phase** (both feet off the ground between push-off and opposite foot strike) clearly differentiated from Quiet Walk.
- Head and torso path stays smooth across the loop seam without chaotic vertical jitter.

### Multi-Direction Scale & Baseline Alignment
- When a character ships with multiple facing directions (e.g., 4-way or 8-way cardinal/diagonal sets), verify across all directions side by side:
  - Identical standing head height (`±2%`) and shoulder width proportion.
  - Identical foot-contact baseline `Y` and horizontal pivot anchor so turning in-place never teleports or shrinks the character.
  - Consistent lighting side and palette ramp across every facing sheet.

## 4. Animation QA Sign-Off Template

| Asset / Action | Vetoes (Must be 0) | Orient (20) | Gait (25) | Torso (15) | Consist (15) | Seam (10) | Clean (10) | 64/128/256px (5) | Total (`/100`) | Visual Sign-Off (`PASS/REJECT`) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `<id>/<action>` | `0` | `0–20` | `0–25` | `0–15` | `0–15` | `0–10` | `0–10` | `0–5` | `0–100` | `PASS/REJECT` |
