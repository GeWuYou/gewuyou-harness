# Motion Parameters & 18-Pitfall Failure Catalog

Use this reference when tuning `portrait_rig.json` physics parameters and diagnosing Round 1–3 QA failures.

## 1. Parameter Quick-Reference Table

| Mode / Block | Typical Use | Safe Parameter Range | Hard Invariant / Gate |
| :--- | :--- | :--- | :--- |
| `rigid` | Head, blink, body, limbs, weapons, crowns | `amplitude = 0`; head `pendulumDeg <= 1.5`; limbs `<= 3.0`; `floatEnabled = false` | Blink & accessories must match host pin/motion/pivot (Gates C, S6). |
| `linear` | Front bangs, side locks, short ribbons, tassels | `amplitude: 0.006–0.018`, `periodMult: 2–3`, `fixedRadius: 0.03–0.08` | Zero flips; edge stretch in `[0.65, 1.35]` (Gate A). |
| `strand_flow` | Wide back hair, veils, capes, long skirts | `amplitude: 0.010–0.024`, `waveFreq: 0.8–1.8`, `periodMult: 1–2`, `irregularity: 0.15–0.40`, `strandSpread: 1.0–2.0` | Zero flips; stretch `[0.65, 1.35]`; underlap `>= 1.5x` max disp (Gates A, U). |
| `spline_flow` | U-bent ponytails, twintails, flowing ribbons | `amplitude: 0.008–0.022`, `waveFreq: 0.8–1.8`, `periodMult: 1–3` | **`amplitude * 2*pi * waveFreq < 0.30`**; zero flips (Gate A). |
| `chestBounce` | Isolated torso breath on `body` | `rx <= 0.040`, `ry <= 0.038`, `breathLift: 0.002–0.006`, `jiggleAmp: 0.000–0.002`, `periodMult: 1` | **`breathSwell == 0`**; protected shoulders `< 0.2px` (Gate F). |
| `zDepth` | Draw ordering across layers | Monotonic spacing by 10s (e.g., `0, 10, 20, ..., 100`) for easy insertions | Preserve sandwich order `back_leg < swing_leg < foreground_cloth`. |

## 2. Seamless Loop Math

Every animated channel evaluates over normalized loop phase `t in [0, 1]` using `theta = 2 * pi * periodMult * t + phaseOffset`:

- Requiring `periodMult` to be a **positive integer** (`1, 2, 3, ...`) guarantees `sin(theta(0)) == sin(theta(1))` and `cos(theta(0)) == cos(theta(1))` for both primary and integer-harmonic (`2 * theta`) terms.
- Never use fractional `periodMult` (such as `1.5` or `0.75`) or uncoupled wall-clock timers; they produce an unavoidable jump at loop wrap (caught by Gate B).
- Stagger sibling locks and ribbons using `phaseOffset` (e.g., `0.0`, `0.9`, `1.8` radians) rather than fractional periods.

## 3. Distilled Catalog of 18 Blocking Pitfalls

| # | Pitfall | Symptom | Root Cause | Fix / Gate |
| ---: | :--- | :--- | :--- | :--- |
| 1 | **Translucent tinting** | Veils or sheer sleeves turn milky/opaque or tint underlying skin grey. | Prompt omitted `translucent: true` or model filled alpha with solid pigment. | Regenerate with `translucent: true` and native semi-transparent RGBA; inspect on both white and checkerboard (Round 1). |
| 2 | **Whole-face blink flicker** | Eyebrows, nose bridge, or skin tone subtly jump during blinks. | Blink layer repainted the entire head instead of eyes only. | Restrict `blink` layer strictly to `eyeEllipses` below eyebrows; lock to `head` (Gate C). |
| 3 | **Seasick camera sway** | Entire portrait drifts or bobs uncomfortably inside dialogue UI. | Enabled global `camera` motion or `floatEnabled: true` on `body`/`head`. | Disable `camera.enabled` and set `floatEnabled: false` on core parts (Advisory Gate G). |
| 4 | **Rubber-band hair** | Hair stretches like elastic putty or thins unnaturally at peaks. | Excessive `amplitude`, missing `fixedRadius`, or unpinned scalp root. | Anchor root with `pin` + `fixedRadius`, reduce `amplitude`, verify stretch `[0.65, 1.35]` (Gate A). |
| 5 | **Back-hair seam cracks** | Background peeks through between neck/shoulders and back hair. | Back hair was cut around neck/torso instead of painted continuously behind. | Repaint intact back-hair curtain with `underlapPx >= maxDisp * 1.5` (Gate U, Round 1). |
| 6 | **Stiff bangs** | Forehead bangs stay frozen like a plastic helmet while back hair flows. | Bangs left merged into `head` or assigned `rigid` mode. | Split bangs onto `linear` layer with `parentPivot` on `head` and `periodMult: 2–3`. |
| 7 | **Veil-skirt gap** | Hard horizontal split opens between translucent veil and lower skirt. | Veil ended at skirt hemline without overlap margin or shared phase. | Extend veil `fillUnder` past hemline with `underlapPx >= 1.5x` max displacement (Gate U). |
| 8 | **Forearm / weapon z-order** | Weapon handle clips in front of fingers or behind the wrong sleeve. | Single merged hand+arm layer cannot sandwich a held prop. | Use sandwich layers (`rear_arm < weapon < front_fingers`) with matched grip pivot. |
| 9 | **Balloon chest** | Entire upper torso inflates like a balloon during breathing. | `breathSwell > 0` or overly wide `rx`/`ry` Gaussian radii. | Set `breathSwell = 0`, `rx <= 0.040`, `ry <= 0.038` (Gate F). |
| 10 | **U-bend fold flips** | Twintail or curved ribbon pinches, self-intersects, or turns inside out. | `spline_flow` wave too steep (`amplitude * 2*pi * waveFreq >= 0.30`). | Lower `amplitude` or `waveFreq` until `amplitude * 2*pi * waveFreq < 0.30` and `flips == 0` (Gate A). |
| 11 | **Shoulder / hip crack** | Detachment gap appears at shoulder or hip crease during idle sway. | Limb `pendulumDeg > 3.0` or pivot placed off the true anatomical joint. | Move `pin` root `(x0, y0)` to anatomical joint center, cap `pendulumDeg <= 3.0`, add `underlapPx`. |
| 12 | **Overlapping knee pop** | Rear knee abruptly clips or pops over foreground skirt/coat. | Incorrect `zDepth` order or cropped upper-leg silhouette. | Enforce sandwich order `back_leg < swing_leg < foreground_cloth` with full thigh/knee repaint. |
| 13 | **Duplicate occluder rim ghosting** | Faint double outline trails behind bangs, ribbons, or collars. | Lower layer retained an outline trace of the removed upper occluder. | Repaint lower layer cleanly with `remove` + `fillUnder`; verify over pure white (Round 1). |
| 14 | **Exhale shoulder crack** | Shoulders shift slightly on exhale and open a hairline seam against sleeves. | `chestBounce` Gaussian tail leaks `>= 0.2px` onto shoulder boundary. | Tighten `rx`/`ry` and shift `(cx, cy)` inward until all `qa.protectedPoints < 0.2px` (Gate F). |
| 15 | **S1 black-core pixels** | Dark muddy fringes or opaque black cores appear inside semi-transparent areas. | Premultiplied-alpha corruption or non-native matting/chroma keying. | Regenerate using native transparent RGBA output only; ban chroma-key scripts (Round 1). |
| 16 | **S4 cut-along-occluder rims/holes** | Lower layer has a clean cutout silhouette shaped like the upper layer. | Prompt asked to "erase/cut" without instructing to paint the intact object underneath. | Repaint whole intact object with explicit `fillUnder` and `underlapPx` budget (Round 1, Gate U). |
| 17 | **Static orphan drop shadows** | Shadow of a swaying bang or ribbon stays frozen on face/clothes. | Baked cast shadow was not removed from the receiving lower layer. | Add the moving caster to `dropShadowsOf` on the lower layer and repaint clean lighting (Round 1). |
| 18 | **Accessory sliding & straight mask cuts** | Hairpin drifts off hair, or layer terminates in an artificial ruler-straight crop. | Accessory missing host binding (`parentPivot`/pin mismatch), or hard rectangular mask cut. | Bind accessory to host in `qa.accessoryPairs` (Gate S6) and repaint natural organic edges (Round 1). |
