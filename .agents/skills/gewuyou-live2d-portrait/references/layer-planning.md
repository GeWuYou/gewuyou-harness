# Layer Planning & Decomposition Reference

Use this guide when authoring `layer_plan.json` and `portrait_rig.json` for a layered 2D live portrait. Keep total non-background part layers `<= 24`.

## 1. 4-Question Split Criteria

Only split a visual element into its own layer when at least one of the following four answers is **yes**:

1. **Independent Motion**: Does it sway, breathe, blink, or pulse with a different mode, amplitude, or `periodMult` than its neighbor?
2. **Depth Crossing**: Does it pass visually behind one moving part and in front of another (requiring a distinct `zDepth` slot)?
3. **Material / Blend Mode**: Is it translucent (veil, sheer sleeve, ribbon) or additive emissive (`kind: "glow"`) that must not contaminate opaque shading?
4. **Surgical Replacement**: Is it a localized state overlay such as `kind: "blink"` that swaps over a static region without disturbing the rest of the face?

If all four answers are **no**, merge the element into its rigid parent layer to preserve silhouette cohesion and stay within the 24-layer budget.

## 2. Recommended Layer Catalog (Back to Front)

| Order | Suggested Layer Group | Typical `kind` | Typical `sway.mode` | Notes |
| ---: | :--- | :--- | :--- | :--- |
| 1 | Backdrop / atmosphere | `background` | `rigid` | Optional opaque backdrop; excluded from the 24-part cap. |
| 2 | Outer veil / cape / back cloak | `part` | `strand_flow` | Mark `translucent: true` for sheer fabrics. |
| 3 | Back hair bulk | `part` | `strand_flow` | Paint full continuous curtain behind neck, shoulders, and torso. |
| 4 | Twintails / long ponytails | `part` | `spline_flow` | Pin at tie/scrunchie root; respect `amplitude * 2*pi * waveFreq < 0.30`. |
| 5 | Back leg (sandwich rear) | `part` | `rigid` | Behind swing leg and foreground skirt/coat hem. |
| 6 | Torso / body base | `part` | `rigid` | Hosts isolated `chestBounce`; never float or sway torso. |
| 7 | Back arm / rear sleeve | `part` | `rigid` | Joint-pinned at shoulder (`<= 3 deg`). |
| 8 | Swing leg / lower garment inner | `part` | `rigid` / `linear` | Middle layer in sandwich limb ordering. |
| 9 | Main clothing / foreground skirt / sash | `part` | `rigid` / `strand_flow` | Foreground cloth covers limb joints cleanly. |
| 10 | Head base | `part` | `rigid` | Subtle `pendulumDeg <= 1.5`; parent pivot for face-attached hair & pins. |
| 11 | Blink overlay | `blink` | `rigid` | Surgical `eyeEllipses` strictly below eyebrows; locked to `head`. |
| 12 | Emissive eyes / rune / gem glow | `glow` | `rigid` | Uses integer `pulse.periodMult` (2–3); locked to host pivot. |
| 13 | Side locks & front bangs | `part` | `linear` | Inherit `head` via `parentPivot`; gentle tip sway. |
| 14 | Hairpins / earrings / headwear accessories | `part` | `rigid` / `linear` | Strictly host-bound to `head` (or ear/collar host). |
| 15 | Front arm / hand | `part` | `rigid` | Joint-pinned (`<= 3 deg`); coordinate z-order with held weapon. |
| 16 | Held weapon / prop | `part` | `rigid` | Grip remains anchored; split hand overlay if fingers wrap in front of hilt. |

### Sandwich Limb Ordering

When a character's skirt, coat tail, or cloak overlaps crossed or striding legs, enforce strict sandwich depth ordering:

```text
back_leg  <  swing_leg  <  foreground_cloth
```

- Paint the entire upper thigh/knee on `back_leg` and `swing_leg` under `foreground_cloth` so subtle leg or skirt motion never reveals a clipped knee edge or sudden z-pop.
- Apply the same sandwich rule to weapons gripped by a foreground hand: `rear_sleeve < weapon_shaft < front_fingers`.

## 3. Displacement Budget & Underlap Formula

Whenever an upper moving layer occludes a lower layer, the lower layer MUST paint continuous intact artwork underneath (`fillUnder`) with an extension margin `underlapPx` satisfying **Gate U**:

```text
underlapPx >= max(maxDispPx(upper_i)) * 1.5
```

Compute `maxDispPx(layer)` on a `canvasWidth x canvasHeight` canvas (`S = max(canvasWidth, canvasHeight)`) as the additive worst-case bound of all active motion terms on that upper layer:

1. **Sway (`sway_px`)**:
   - `rigid`: `0`
   - `linear` or `spline_flow`: `|amplitude| * S`
   - `strand_flow`: `|amplitude| * (1 + 0.35 * |irregularity|) * S`
2. **Local Pendulum (`pendulum_px`)**:
   - `radians(|pendulumDeg|) * maxLeverPx(bounds, localPinRoot)`
   - `maxLeverPx` is the maximum Euclidean pixel distance from `(pin.x0 * W, pin.y0 * H)` to the four corners of `bounds`.
3. **Inherited Parent Pivot (`parent_pivot_px`)**:
   - `radians(|parentPivot.pendulumDeg|) * maxLeverPx(bounds, parentPivot)` (0 if no `parentPivot`).
4. **Float (`float_px`)**:
   - `|floatAmp| * canvasHeight` if `motion.floatEnabled` is true, else `0`.
5. **Chest Bounce (`chest_px`)**:
   - `(|breathLift| + |jiggleAmp| + 0.5 * |breathSwell|) * canvasHeight` if `chestBounce` is present, else `0`.

Sum:

```text
maxDispPx = sway_px + pendulum_px + parent_pivot_px + float_px + chest_px
```

> Example (`1024 x 1024`): A bang layer (`linear`, `amplitude = 0.012`, `pendulumDeg = 1.0`, `parentPivot.pendulumDeg = 1.0`, lever `~200px`) yields `sway_px = 12.3`, `pendulum_px = 3.5`, `parent_pivot_px = 3.5`, `maxDispPx = 19.3px`, so the underlying `head` layer requires `underlapPx >= 29px` (round up to `32px`).

## 4. Shadow Ownership

- **Cast / Drop Shadows (`dropShadowsOf`)**: Shadows cast by a *moving* upper layer (bangs on forehead, ribbon on skirt, cape on legs) MUST be removed from the lower layer by listing the caster in `dropShadowsOf`. Static baked drop shadows become glaring "orphan shadows" the moment the upper layer sways.
- **Attached / Ambient Shadows**: Self-occlusion folds inside a single rigid piece (under chin on neck if neck+head move together, fabric creases inside one skirt layer) stay painted on that layer.

## 5. Anatomical Joint Pinning & Accessory Host-Binding

- **Anatomical Joint Pinning**: Pin rotating limbs (`arm`, `forearm`, `leg`, `head`) strictly at their true anatomical joint (`shoulder`, `elbow`, `hip`, `neck_base`). Keep limb `pendulumDeg <= 3.0` (and head `<= 1.5`) so joints never pull apart or pinch sleeves.
- **Accessory Host-Binding (Gate S6)**: Every small ornament mounted on a moving body part (hairpin on `head`, brooch on `torso`, earring on `head`, tassel on `weapon`) must be registered in `qa.accessoryPairs` as `{"accessory": "<id>", "host": "<host_id>"}` and copy the host's exact `pin` root `(x0, y0)`, `motion.pendulumDeg`, `motion.phaseOffset`, `motion.periodMult`, and `parentPivot`. Never leave an accessory static while its host pivots.

## 6. Schema Example (`layer_plan.json` & `portrait_rig.json`)

```json
{
  "canvasWidth": 1024,
  "canvasHeight": 1024,
  "masterRef": "master_ref.png",
  "camera": { "enabled": false },
  "layers": [
    {
      "id": "hair_back",
      "kind": "part",
      "role": "hair_back",
      "zDepth": 10,
      "part": "Full back hair curtain behind shoulders and torso",
      "remove": ["body", "head", "front_bangs"],
      "fillUnder": ["neck", "shoulders", "upper_torso"],
      "dropShadowsOf": ["head", "body"],
      "translucent": false,
      "references": ["master_ref.png"],
      "styleLock": "Match master_ref line weight, shading palette, native transparent RGBA",
      "bounds": [0.22, 0.16, 0.78, 0.88],
      "pin": { "x0": 0.50, "y0": 0.22, "x1": 0.50, "y1": 0.86, "fixedRadius": 0.08, "influenceRadius": 0.62 },
      "sway": { "mode": "strand_flow", "amplitude": 0.016, "waveFreq": 1.2, "periodMult": 1, "phaseOffset": 0.0, "directionDeg": 0.0, "irregularity": 0.25, "strandSpread": 1.4 },
      "motion": { "pendulumDeg": 0.0, "periodMult": 1, "phaseOffset": 0.0, "floatEnabled": false },
      "occludedBy": ["body", "head"],
      "underlapPx": 36
    },
    {
      "id": "head",
      "kind": "part",
      "role": "head",
      "zDepth": 50,
      "bounds": [0.38, 0.14, 0.62, 0.38],
      "pin": { "x0": 0.50, "y0": 0.36, "x1": 0.50, "y1": 0.14, "fixedRadius": 0.0, "influenceRadius": 0.0 },
      "sway": { "mode": "rigid", "amplitude": 0.0, "waveFreq": 0.0, "periodMult": 1, "phaseOffset": 0.0 },
      "motion": { "pendulumDeg": 1.0, "periodMult": 1, "phaseOffset": 0.0, "floatEnabled": false },
      "occludedBy": ["front_bangs"],
      "underlapPx": 32
    },
    {
      "id": "blink",
      "kind": "blink",
      "role": "blink",
      "zDepth": 55,
      "bounds": [0.42, 0.22, 0.58, 0.29],
      "pin": { "x0": 0.50, "y0": 0.36, "x1": 0.50, "y1": 0.14, "fixedRadius": 0.0, "influenceRadius": 0.0 },
      "sway": { "mode": "rigid", "amplitude": 0.0, "waveFreq": 0.0, "periodMult": 1, "phaseOffset": 0.0 },
      "motion": { "pendulumDeg": 1.0, "periodMult": 1, "phaseOffset": 0.0, "floatEnabled": false },
      "blink": {
        "headLayerId": "head",
        "eyeEllipses": [
          { "cx": 0.46, "cy": 0.255, "rx": 0.025, "ry": 0.014 },
          { "cx": 0.54, "cy": 0.255, "rx": 0.025, "ry": 0.014 }
        ],
        "blinkDurationSec": 0.14
      }
    }
  ],
  "qa": {
    "protectedPoints": [
      { "name": "left_shoulder", "x": 0.36, "y": 0.42 },
      { "name": "right_shoulder", "x": 0.64, "y": 0.42 }
    ],
    "accessoryPairs": [
      { "accessory": "hair_pin", "host": "head" }
    ]
  }
}
```

## 7. Pre-Generation Checklist

- [ ] `master_ref.png` is approved by the user and frozen (never edited in place).
- [ ] Total non-background part layers `<= 24`.
- [ ] Every occluded lower layer lists its moving upper occluders in `occludedBy`, declares `fillUnder`, and sets `underlapPx >= maxDisp * 1.5`.
- [ ] Every moving caster's shadow is listed in `dropShadowsOf` on the receiving lower layer.
- [ ] Every prompt requests native transparent RGBA and explicitly bans `checkerboard`, `green screen`, `solid background`, and `white background`.
- [ ] Every prompt instructs drawing the whole intact object behind removed occluders (never trimming along an upper silhouette).
- [ ] Every accessory mounted on a moving layer is listed in `qa.accessoryPairs`.
- [ ] Left/right shoulder points are recorded in `qa.protectedPoints` whenever `chestBounce` is enabled.
