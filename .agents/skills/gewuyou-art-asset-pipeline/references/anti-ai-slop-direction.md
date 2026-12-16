# Anti-AI-Slop Art Direction Checklist

Use this Art Director gate before locking concept anchors, batch-generating textures, or approving assets for engine import. Every rule targets a recurring visual failure mode of raw generative 2D game art.

## 1. Decouple Aesthetics, Space, Motion, and Lighting

- **AI models** own concept exploration, base material readability, and static character/prop identity masters.
- **Explicit data maps** own spatial layout, walkability, occlusion masks, depth sorting, and collision bounds—never rely on painted shading inside a flat plate to imply gameplay space.
- **Engine shaders and code** own dynamic motion, swaying foliage, water ripples, muzzle/hit VFX, and unified scene lighting. Mixing pre-baked motion or conflicting baked light directions into static sprites makes composites immediately read as pasted stickers.

## 2. Detail Reduction (归约细节灭高频冗余)

- Generative models over-render micro-cracks, noisy surface grit, random glowing dots, and pre-baked energy wisps that shimmer into visual mud at in-game scale.
- Before engine import, simplify and merge noisy high-frequency speckles into clean, legible value planes.
- Strip all pre-baked VFX (flares, floating sparks, painted reflections, smoke clouds) from static plates and idle sprites so real-time particles and shaders remain the sole motion layer.

## 3. Ban AI Cliché Palettes & Embrace Hue Shifting

- Reject default generative shortcuts—especially generic dark-slate + electric-cyan / magenta neon soup—unless a project's style bible explicitly demands that look and bounds its usage.
- Enforce **70 / 20 / 10 value discipline**:
  - **70% dark ground/background floor** (`<30%` luminance) so playable silhouettes and projectiles read effortlessly.
  - **20% structural midtones** defining architecture, terrain edges, and main armor/clothing mass.
  - **10% bounded focal accents** reserved for faction reads, interactive targets, and active states.
- Build **5–9 step hue-shifted ramps** instead of scaling RGB brightness linearly toward pure black or pure white: shift shadows toward cool blue-violet and highlights toward warm yellow/ivory (or the inverse where the style bible specifies warm shadows / cool zenith light).

## 4. Unified Texel & Logical Pixel Step

- Terrain tiles, environmental props, structures, and units must share one consistent texel density (or logical pixel step in pixel-art projects).
- Reject mixed-resolution composites (e.g., hyper-detailed high-res painted portraits/props placed next to chunky low-res units or mismatched outline thicknesses). Verify stroke weight and pixel density side by side at target viewport scale before approving a wave.

## 5. Ban AI-Generated 9-Slice UI Chrome

- Never ship raw AI-generated 9-slice panels, buttons, or HUD borders as production UI chrome. Generative frames routinely suffer from asymmetric corner bevels, uneven border thickness, fuzzy inner edges, and noisy neon gradients that stretch poorly.
- Route UI chrome, frames, badges, and 9-slice containers to deterministic procedural baking (`$gewuyou-game-ui-craft`) so corner radii, padding, contrast ratios, and crisp 1px borders stay mathematically exact.

## 6. Ban Brightness-to-Normal Hacks

- Never run a Sobel filter or grayscale-luminance height approximation over a painted diffuse texture to fake 2D normal maps.
- Diffuse brightness encodes painted highlights, albedo color, and ambient occlusion—not surface inclination—so brightness-to-normal filters invert crevices, flatten curved forms, and create plastic-looking creases under dynamic lights.
- Use analytic geometric normals (spheres, cylinders, bevels), baked 3D/SDF normals, or hand-authored directional normal layers instead.

## 7. 3×3 Multi-Candidate Exploration Before Lock

- Never jump straight from a first prompt to batch asset production.
- Generate a **3×3 exploration matrix** (`3 distinct structural compositions × 3 lighting/value moods`) for every new biome, faction archetype, or hero anchor.
- Critique the 9 candidates at target gameplay zoom (silhouette clarity, 70/20/10 hierarchy, focal read), pick the winning structure and winning mood, freeze the style swatch, and only then fan out into batches.

## 8. Right-Sized Image-Model Placement

- Place image generation where its strengths align with production reality:
  - **High-fit**: Concept exploration matrices, high-resolution static character identity masters, layered live-portrait source art, and detail-reduced environmental key plates.
  - **Poor-fit**: Brute-forcing `4×4` green-screen micro-unit animation sheets where frame-to-frame anatomy, perspective, and foot contact drift uncontrollably.
- For consistent multi-frame/multi-angle small units and crisp pixel animation, prefer 3D-to-Pixel / SDF baking or low-poly rigged renders (`$gewuyou-vfx-workbench`), and for expressive dialogue busts prefer layered mesh animation (`$gewuyou-live2d-portrait`).

## Pre-Import Sign-Off Gate

| Check | Pass Criteria | Action on Failure |
| --- | --- | --- |
| Separation of concerns | Static asset has no baked VFX, painted reflections, or conflicting shadows | Strip/repaint or regenerate with Recipe H |
| Detail reduction | Readable large/medium shapes at in-game zoom; no noisy surface speckle soup | Simplify value planes before downscaling |
| Value & hue ramp | Follows 70/20/10 hierarchy and 5–9 step hue-shifted ramps; no unrequested neon cliché | Re-grade or regenerate against locked swatch |
| Texel / outline parity | Matches terrain/prop/unit texel step and outline weight at 1× gameplay zoom | Re-scale from master or re-author outline pass |
| UI chrome & normals | Zero AI-generated 9-slice chrome; zero diffuse-luma Sobel normal hacks | Route UI to `$gewuyou-game-ui-craft`; bake analytic/3D normals |
| Exploration & fit | Anchor chosen from 3×3 matrix; pipeline matches asset type | Run 3×3 matrix or switch to 3D/SDF/mesh pipeline |
