# Interactive Visual Workbench UX Architecture

Standardized UX architecture for in-engine and standalone visual, material, shader, UI-chrome, and character/portrait tuning workbenches.

Conceptual architecture distilled from lightweight open-source visual lab patterns (MIT `godot-lighting-lab`, `pixel-art-water-vfx-demo`, and `Jeff-live2d`).

## 1. Off-Axis Viewport Centering & Layout Geometry

A common workbench defect is centering the specimen at raw window `(width / 2, height / 2)` so left/right inspector drawers overlap the artwork.

- **Collapsible dual-rail layout**:
  - **Left rail (optional/collapsible)**: Asset/preset selector, scene/specimen list, and backdrop presets.
  - **Right rail (collapsible)**: Curated tuning inspector (grouped parameters, debug view toggles, export actions).
  - **Top/bottom thin status strip**: Current specimen name, zoom %, active A/B slot, and keybind hint.
- **Dynamic safe-rect centering**:
  - Compute the unobstructed canvas rectangle:
    - `safe_left = left_rail.visible ? left_rail.size.x : 0`
    - `safe_right = viewport_width - (right_rail.visible ? right_rail.size.x : 0)`
    - `safe_center_x = (safe_left + safe_right) * 0.5`
  - Drive 2D camera offset or 3D frustum shift (`Camera3D.h_offset` / sub-viewport projection center) from `safe_center_x - viewport_width * 0.5`.
  - When the user presses `H` to hide chrome or collapses a sidebar, smoothly re-center the specimen inside the new unobstructed canvas without losing zoom level.

## 2. Standard Hotkey & Viewport Navigation Contract

Use one consistent hotkey contract across every workbench so developers and artists never relearn controls:

| Input | Action | Notes |
| :--- | :--- | :--- |
| `1` / `2` | Recall A / B snapshot (`Shift+1` / `Shift+2` to store) | Enables instant flicker-free visual comparison of two parameter sets |
| `Tab` | Flip between Snapshot A and Snapshot B | Zero eye movement off the specimen while comparing |
| `C` (hold) | Hold-to-compare baseline / master default | Releasing `C` immediately restores current working state |
| `H` | Toggle all workbench UI chrome | Lets reviewer inspect framing and contrast cleanly |
| `Space` | Play / Pause animation or simulation clock | Essential for inspecting animated shaders, particles, and idle motion |
| `F12` | Capture clean PNG snapshot | Captures unobstructed specimen canvas with deterministic filename + optional sidecar JSON |
| `Mouse Wheel` | Cursor-centered zoom (`50%`–`400%`) | Anchor the world pixel under the mouse cursor so zooming never drifts the inspection point |
| `Middle / Right Drag` | Pan canvas | Smooth 1:1 screen-pixel pan |
| `Double-Click` / `R` | Reset pan & zoom (`100%` centered in safe rect) | Fast recovery from deep pixel inspection |

## 3. Backdrop Switcher (Defect-Discovery Discipline)

Every workbench must provide a one-click backdrop switcher with at least four modes:

| Backdrop | Color / Pattern | Defects It Immediately Exposes |
| :--- | :--- | :--- |
| **In-Scene** | Representative gameplay/menu environment | Real-world value contrast, palette harmony, and readability against live art |
| **Dark Matte** | Neutral dark `#15171C` (or target game surface) | Vanished dark top/bottom edges (`UIB001`/`UIB003`), bright matte halos, overly harsh neon accents |
| **Pure White** | `#FFFFFF` | Dark premultiplied-alpha fringes, dirty semi-transparent smudges, faint unclipped bounding boxes |
| **Alpha Checkerboard** | Alternating `#2A2E37` / `#3B414D` (8px or 16px) | Black-core transparency cracks, unintended translucent center fills, off-by-one alpha clipping |

## 4. Isolated Debug Views & Curated Parameter Controls

Avoid dumping 40 raw shader uniforms into an unorganized scroll list:

- **Isolated Debug Views (mutually exclusive radio strip)**:
  - `Final` (full lit/composited result)
  - `Albedo` (unlit base surface color — checks saturation and hue-shifted ramps)
  - `Clay Gray` (neutral mid-gray material under current lighting — isolates silhouette, bevel read, and lighting balance)
  - `Normal` (tangent/screen-space normal visualization — verifies bevel curvature and symmetry)
  - `Metallic / Specular` (material response mask)
  - `Weight / Coverage Heat` (alpha coverage, 9-slice margin overlay, or overdraw heat map)
- **Minimal Curated User-Facing Controls**:
  - Expose 5–10 high-leverage semantic sliders grouped by visual intent (e.g., *Surface & Grain*, *Bevel & Lighting*, *Accent & State*), with sensible min/max clamps and per-row reset buttons.
  - Keep internal/diagnostic math knobs collapsed under an *Advanced* foldout.
- **Diff-from-Default Parameter Export**:
  - Store an immutable `DEFAULTS` dictionary alongside live `state`.
  - Provide `Copy Diff JSON` / `Export Preset` actions that serialize **only** keys where `abs(state[k] - DEFAULTS[k]) > epsilon` (or `state[k] != DEFAULTS[k]`).
  - Annotate exported presets with `schemaVersion`, `basePreset`, and timestamp-free deterministic key ordering so diffs stay clean in version control.
