# SDF 3D-to-Pixel & Low-Poly Pixel Baking for Units & Mechs

Product-neutral workflow for producing crisp, multi-angle, license-clean, zero-AI-slop pixel units, turrets, vehicles, drones, and mechs (conceptual reference: MIT `Jeff-FX-forge/docs/robots_CN.md` & `jeff-map-studio/STYLES.md`).

Use either code-driven 3D Signed Distance Fields (SDFs) or clean low-poly 3D meshes (e.g., Blender) as the volume source, then feed the rasterized depth, normal, and material-ID buffers into the same deterministic pixel-quantization and finishing pass.

## 1. The 9-Step Baking Pipeline

1. **Separate pose data from geometry code**:
   - Keep animation poses, leg stride phases, turret yaw, recoil offsets, and part transforms in declarative pose tables/structs decoupled from the SDF or mesh part builders.
   - Animating should mean editing pose keys—never rewriting chassis geometry math.
2. **Compose primitive SDFs + surface detail callbacks**:
   - Sculpt silhouettes from clean primitives (rounded boxes, capsules, cylinders, spheres, ellipsoids, smooth-min/boolean cuts) assigned explicit integer `partId` and `materialId` tags.
   - Apply panel seams, rivets, vents, and bevel grooves through deterministic surface-detail callbacks evaluated after primary ray/surface hits so micro-detail enriches shading without destabilizing coarse raymarching or silhouette contours.
3. **Lock a fixed orthographic camera & fixed light; rotate the model**:
   - Configure a fixed orthographic projection matching the game's tactical angle (e.g., top-down or 3/4 isometric pitch) and a fixed directional key/rim light.
   - Rotate the **model** around its vertical axis to generate 4-, 8-, or 16-way headings; never orbit the camera or light, or highlights will jump unnaturally between headings.
4. **Quantize shading to 5–9 hue-shifted stops + 4x4 ordered dithering**:
   - Evaluate continuous directional + rim/ambient lighting per pixel, then quantize per `materialId` onto a curated **5–9 stop hue-shifted ramp** (cool-shifted shadows, saturated midtones, warm-shifted highlights).
   - Apply a 4x4 Bayer ordered dither threshold before ramp indexing so rounded armor and cylindrical barrels read with crisp pixel texture instead of muddy gradients or flat cel bands.
5. **Run a dedicated pixel-art finishing pass**:
   - **Outer dark outline**: Trace a clean 1px dark border around the opaque silhouette (`alpha > 0` adjacent to `alpha == 0`).
   - **Lighter lit-side edge**: Lift top/key-lit silhouette border pixels one ramp stop lighter than the shadowed outline to enhance form separation on dark terrain.
   - **Inter-part dark occlusion seam**: Insert a dark crease pixel where adjacent pixels have different `partId` values and a meaningful depth step, separating arms, turrets, and armor plates cleanly.
   - **Orphan-pixel cleanup**: Scan for isolated 1px speckles whose 4-neighbors all belong to other tones and merge them into the dominant neighbor color to eliminate single-pixel shimmer during motion.
6. **Composite a separate additive light pass**:
   - Render emissive optics, reactor cores, thruster plumes, and weapon charge into an independent `Additive Light` buffer rather than baking bloom into quantized albedo.
   - Split rear and front emitters around the opaque body mask (see Pitfall #3 below) so engine glow stays occluded when behind the chassis.
7. **Review full turn-arounds & action contact sheets**:
   - Export all headings and animation frames onto neutral dark (`#12161E`), mid-gray (`#505864`), and target-terrain swatch sheets; inspect at both 1x native pixel size and 2x/4x magnified views.
   - Verify silhouette legibility, heading symmetry, and limb read before touching game integration.
8. **Expose minimal curated tuning controls**:
   - Limit workbench parameters to a small curated set (light direction, dither strength, outline/seam depth threshold, rim bias, palette ramp selector). Avoid sprawling free-form sliders that encourage visual drift across unit families.
9. **Lock deterministic golden-frame hashes in CI**:
   - Seed all procedural noise/callbacks deterministically and record golden-frame hashes (covering both `Color` and `Additive Light` outputs) for representative headings/frames so renderer refactors cannot silently alter baked unit art.

## 2. Practical Pitfalls & Concrete Fixes

| Pitfall | Symptom | Fix |
| --- | --- | --- |
| **Flat fills look like cheap vector art** | 2–3 tone fills read as plastic stickers lacking material weight | Quantize every material to **5–9 hue-shifted stops** with 4x4 ordered dithering plus subtle panel/bevel surface detail callbacks. |
| **Thin undercarriage parts crushed to black** | Narrow legs, axles, or treads under an overhanging hull fall completely into shadow and vanish against dark ground | Slightly thicken undercarriage primitives at logical pixel scale and tag them with a `noShadow` (or clamped ambient-floor) material flag so they remain readable. |
| **Rear additive glow bleeding through body** | Rear thrusters or exhaust lights shine right through the opaque chassis during front/side headings | Draw rear emitters into the additive buffer first, **clear/mask all additive pixels overlapping the opaque hull**, then draw front emitters on top. |
| **Outline border eaten by overlapping trim** | Decals, stripes, or cockpit trim painted over the sprite overwrite the outer silhouette edge | Always execute the outer dark outline, lit-side edge, and inter-part occlusion seam as the **final post-pass** over the completed color/part-ID/depth buffers. |
| **Screen-aligned vertical symmetry vs true perspective offset** | Mirroring 2D screen pixels breaks 3/4 depth on shoulders, twin barrels, or angled treads | Author and mirror symmetry in **3D model space** before orthographic projection so near/far perspective offsets stay physically consistent. |
| **Odd vs even pixel width centering** | A 1px center spine on an even-width canvas (or 2px split spine on odd width) causes lopsided 1px jitter across turns | Pick one canvas parity per unit class (odd width for 1px centerlines, even width for 2px dual-rail hulls) and align the projection origin to half-pixel centers consistently. |
| **Alternating stride wave timing** | Linear or in-phase leg oscillations look robotic or slide over the ground | Offset contralateral limbs by half a cycle (180 deg), pair eased plant/lift curves with subtle vertical hull bob on foot contact, and test in a looping walk-cycle sheet. |
| **LCM loop durations across sub-animations** | Independent idle cycles (e.g., 6-frame hover, 8-frame radar spin, 12-frame core pulse) snap visibly at wrap-around | Set the master loop length to the **least common multiple (LCM)** of active sub-cycles (e.g., 24 frames) or harmonic divisors so every cycle wraps seamlessly. |
| **Mismatched pixel density (mixels)** | Units look pasted onto terrain because sprite texels differ in size from tiles and props | Enforce one **unified logical pixel step** (world units per logical pixel) across terrain, props, and baked unit sprites; avoid arbitrary fractional node scaling on crisp pixel layers. |
