#!/usr/bin/env python3
"""Generate a zero-dependency, single-file offline HTML sprite workbench."""

from __future__ import annotations

import base64
import html
import json
from typing import Iterable


def _safe_json_for_script(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def render_workbench_html(
    sheet_png_bytes: bytes,
    meta: dict,
    *,
    title: str = "2D Sprite Workbench",
    sandbox_mode: str = "topdown",
    fps: float = 9.0,
    row_labels: Iterable[str] | None = None,
) -> str:
    """Render a standalone offline HTML5 workbench with onion-skin offset editing and WASD sandbox."""
    b64 = base64.b64encode(sheet_png_bytes).decode("ascii")
    rows = max(1, int(meta.get("rows", 1)))
    cols = max(1, int(meta.get("cols", 1)))
    raw_rf = meta.get("row_frames")
    if isinstance(raw_rf, list) and len(raw_rf) >= rows:
        row_frames = [max(1, min(cols, int(raw_rf[r]))) for r in range(rows)]
    else:
        row_frames = [cols] * rows

    animations = meta.get("animations") if isinstance(meta.get("animations"), dict) else {}
    inv_anim: dict[int, str] = {}
    for name, idx in animations.items():
        if isinstance(idx, int) and 0 <= idx < rows and idx not in inv_anim:
            inv_anim[idx] = str(name)

    provided_labels = [str(s).strip() for s in (row_labels or []) if str(s).strip()]
    resolved_labels: list[str] = []
    for r in range(rows):
        if r < len(provided_labels):
            resolved_labels.append(provided_labels[r])
        elif r in inv_anim:
            resolved_labels.append(inv_anim[r])
        else:
            resolved_labels.append(f"row_{r}")

    mode = "sidescroller" if sandbox_mode == "sidescroller" else "topdown"
    config = {
        "title": title,
        "sandboxMode": mode,
        "fps": max(1.0, min(60.0, float(fps))),
        "meta": {
            **meta,
            "cols": cols,
            "rows": rows,
            "row_frames": row_frames,
            "animations": animations,
        },
        "rowLabels": resolved_labels,
        "dataUri": f"data:image/png;base64,{b64}",
    }
    safe_title = html.escape(title)
    cfg_json = _safe_json_for_script(config)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>
  :root {{
    --bg: #101114;
    --panel: #15171c;
    --well: #0d0f13;
    --border: #313846;
    --accent: #38d9e8;
    --brass: #d6b26e;
    --text: #ebe3d2;
    --muted: #98a3bf;
    --danger: #f05832;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font: 13px/1.45 system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
  }}
  header {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 10px 16px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
  }}
  header h1 {{
    margin: 0;
    font-size: 15px;
    color: var(--brass);
    letter-spacing: 0.4px;
  }}
  .toolbar {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
  button, select, input[type="number"] {{
    background: #1c1f26;
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 4px;
    padding: 4px 9px;
    font-size: 12px;
    cursor: pointer;
  }}
  button:hover {{ border-color: var(--accent); }}
  button.active {{
    background: #1c3640;
    border-color: var(--accent);
    color: #ffffff;
  }}
  button.primary {{
    background: #3d3022;
    border-color: var(--brass);
    color: #fff8e8;
  }}
  .layout {{
    display: grid;
    grid-template-columns: minmax(360px, 1.15fr) minmax(340px, 1fr);
    gap: 12px;
    padding: 12px 16px;
  }}
  @media (max-width: 920px) {{ .layout {{ grid-template-columns: 1fr; }} }}
  .card {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 12px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .card h2 {{
    margin: 0;
    font-size: 13px;
    color: var(--brass);
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .stage-wrap {{
    display: flex;
    justify-content: center;
    align-items: center;
    min-height: 280px;
    background: var(--well);
    border: 1px solid var(--border);
    border-radius: 4px;
    overflow: auto;
    padding: 8px;
  }}
  canvas {{ display: block; }}
  .controls-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }}
  .controls-row label {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    color: var(--muted);
    font-size: 12px;
  }}
  .strip {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    padding: 8px;
    background: var(--well);
    border: 1px solid var(--border);
    border-radius: 4px;
    max-height: 170px;
    overflow-y: auto;
  }}
  .thumb {{
    border: 1px solid var(--border);
    border-radius: 4px;
    padding: 4px;
    background: #15171c;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 3px;
    min-width: 68px;
    cursor: pointer;
  }}
  .thumb.selected {{ border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }}
  .thumb.disabled {{ opacity: 0.38; border-color: var(--danger); }}
  .thumb canvas {{ width: 48px; height: 48px; image-rendering: pixelated; }}
  .thumb-foot {{
    display: flex;
    align-items: center;
    gap: 4px;
    font-size: 11px;
    color: var(--muted);
  }}
  .hint {{ color: var(--muted); font-size: 11px; }}
  .badge {{
    font-size: 11px;
    padding: 2px 6px;
    border-radius: 3px;
    background: #1c1f26;
    color: var(--accent);
    border: 1px solid var(--border);
  }}
</style>
</head>
<body>
<header>
  <h1>{safe_title}</h1>
  <div class="toolbar">
    <span class="hint">Backdrop:</span>
    <button data-bg="dark" class="active">Dark</button>
    <button data-bg="mid">Mid Gray</button>
    <button data-bg="white">White</button>
    <button data-bg="checker">Checker</button>
    <input type="color" id="bgCustom" value="#1e2a24" title="Custom backdrop">
    <button class="primary" id="btnExportPng">Export Adjusted PNG</button>
    <button class="primary" id="btnExportMeta">Export .sheet.json</button>
    <button id="btnExportOffsets">Export offsets.json</button>
  </div>
</header>

<main class="layout">
  <section class="card">
    <h2>
      <span>Frame Inspector &amp; Onion-Skin Alignment</span>
      <span class="badge" id="frameBadge">Row 0 · Frame 0</span>
    </h2>
    <div class="controls-row">
      <label>Row
        <select id="rowSelect"></select>
      </label>
      <button id="btnPlay">Pause (Space)</button>
      <button id="btnPrev">&larr; Prev (A)</button>
      <button id="btnNext">Next (D) &rarr;</button>
      <label>FPS <input type="range" id="fpsSlider" min="1" max="30" step="1"><span id="fpsVal">9</span></label>
      <label>Zoom
        <select id="zoomSelect">
          <option value="1">1x</option>
          <option value="2" selected>2x</option>
          <option value="4">4x</option>
          <option value="8">8x</option>
        </select>
      </label>
      <label><input type="checkbox" id="chkPixel" checked> Nearest</label>
      <label><input type="checkbox" id="chkOnion" checked> Onion Skin (O)</label>
      <label><input type="checkbox" id="chkGuides" checked> Guides</label>
    </div>

    <div class="stage-wrap">
      <canvas id="inspectCanvas" width="256" height="256"></canvas>
    </div>

    <div class="controls-row">
      <span class="hint">Frame Offset (Shift+Arrows):</span>
      <label>dX <input type="number" id="offX" value="0" style="width:60px"></label>
      <label>dY <input type="number" id="offY" value="0" style="width:60px"></label>
      <button id="btnNudgeL">-1 X</button>
      <button id="btnNudgeR">+1 X</button>
      <button id="btnNudgeU">-1 Y</button>
      <button id="btnNudgeD">+1 Y</button>
      <button id="btnResetFrame">Reset Frame</button>
      <button id="btnResetAll">Reset All</button>
    </div>

    <div class="strip" id="frameStrip"></div>
    <div class="hint">Click thumbnail to inspect; uncheck a frame to exclude bad frames from playback and export.</div>
  </section>

  <section class="card">
    <h2>
      <span>Interactive WASD Sandbox</span>
      <span class="badge" id="sandboxState">IDLE</span>
    </h2>
    <div class="controls-row">
      <button data-mode="topdown" id="btnModeTopdown">Top-Down</button>
      <button data-mode="sidescroller" id="btnModeSide">Side-Scroller</button>
      <label>Scale
        <select id="sandboxScale">
          <option value="1" selected>1x (Real)</option>
          <option value="2">2x</option>
          <option value="3">3x</option>
        </select>
      </label>
      <label>Speed <input type="range" id="speedSlider" min="40" max="260" step="10" value="110"><span id="speedVal">110</span> px/s</label>
      <button id="btnTriggerAtk">Attack (J)</button>
      <button id="btnTriggerDeath">Death (K)</button>
      <button id="btnSandboxReset">Reset</button>
    </div>
    <div class="stage-wrap">
      <canvas id="sandboxCanvas" width="460" height="320"></canvas>
    </div>
    <div class="hint">
      Focus page and use <strong>WASD / Arrows</strong> to move (W jumps in Side-Scroller), <strong>J</strong> to attack, <strong>K</strong> to test death, <strong>O</strong> to toggle onion skin.
    </div>
  </section>
</main>

<script>
const CFG = {cfg_json};
const META = CFG.meta;
const CW = META.cell_width;
const CH = META.cell_height;
const ROWS = META.rows;
const COLS = META.cols;
const ROW_FRAMES = META.row_frames;
const ROW_LABELS = CFG.rowLabels;

const state = {{
  row: 0,
  frame: 0,
  playing: true,
  fps: CFG.fps,
  zoom: 2,
  pixelated: true,
  onion: true,
  guides: true,
  bgMode: "dark",
  bgCustom: "#1e2a24",
  sandboxMode: CFG.sandboxMode,
  sandboxScale: 1,
  speed: 110,
  offsets: Array.from({{ length: ROWS }}, (_, r) => Array.from({{ length: ROW_FRAMES[r] }}, () => ({{ x: 0, y: 0 }}))),
  enabled: Array.from({{ length: ROWS }}, (_, r) => Array.from({{ length: ROW_FRAMES[r] }}, () => true)),
}};

const keys = new Set();
const actor = {{
  x: 230, y: 170, vx: 0, vy: 0,
  facing: 1, dir: "down",
  action: "idle", actionTimer: 0,
  animTime: 0, groundScroll: 0, jumpY: 0, jumpVy: 0,
}};

const img = new Image();
img.src = CFG.dataUri;

const inspectCanvas = document.getElementById("inspectCanvas");
const ictx = inspectCanvas.getContext("2d");
const sandboxCanvas = document.getElementById("sandboxCanvas");
const sctx = sandboxCanvas.getContext("2d");

const rowSelect = document.getElementById("rowSelect");
const frameStrip = document.getElementById("frameStrip");
const frameBadge = document.getElementById("frameBadge");
const sandboxStateBadge = document.getElementById("sandboxState");
const offXInput = document.getElementById("offX");
const offYInput = document.getElementById("offY");
const fpsSlider = document.getElementById("fpsSlider");
const fpsVal = document.getElementById("fpsVal");

fpsSlider.value = String(Math.round(state.fps));
fpsVal.textContent = String(Math.round(state.fps));

ROW_LABELS.forEach((label, idx) => {{
  const opt = document.createElement("option");
  opt.value = String(idx);
  opt.textContent = `${{idx}}: ${{label}} (${{ROW_FRAMES[idx]}}f)`;
  rowSelect.appendChild(opt);
}});

function drawBackdrop(ctx, w, h) {{
  if (state.bgMode === "checker") {{
    const sz = 12;
    for (let y = 0; y < h; y += sz) {{
      for (let x = 0; x < w; x += sz) {{
        ctx.fillStyle = ((x / sz + y / sz) % 2 === 0) ? "#2b303a" : "#1b1f27";
        ctx.fillRect(x, y, sz, sz);
      }}
    }}
    return;
  }}
  const map = {{ dark: "#15171c", mid: "#4a4f5a", white: "#ffffff", custom: state.bgCustom }};
  ctx.fillStyle = map[state.bgMode] || "#15171c";
  ctx.fillRect(0, 0, w, h);
}}

function enabledFrames(r) {{
  const out = [];
  for (let c = 0; c < ROW_FRAMES[r]; c++) {{
    if (state.enabled[r][c]) out.push(c);
  }}
  return out.length ? out : [0];
}}

function syncOffsetInputs() {{
  const off = state.offsets[state.row][state.frame] || {{ x: 0, y: 0 }};
  offXInput.value = String(off.x);
  offYInput.value = String(off.y);
  frameBadge.textContent = `Row ${{state.row}} (${{ROW_LABELS[state.row]}}) · Frame ${{state.frame + 1}}/${{ROW_FRAMES[state.row]}} · (${{off.x}}, ${{off.y}})`;
}}

function buildStrip() {{
  frameStrip.innerHTML = "";
  const count = ROW_FRAMES[state.row];
  for (let c = 0; c < count; c++) {{
    const card = document.createElement("div");
    card.className = "thumb" + (c === state.frame ? " selected" : "") + (!state.enabled[state.row][c] ? " disabled" : "");
    const tc = document.createElement("canvas");
    tc.width = CW;
    tc.height = CH;
    const tctx = tc.getContext("2d");
    tctx.imageSmoothingEnabled = false;
    const off = state.offsets[state.row][c];
    if (img.complete && img.naturalWidth > 0) {{
      tctx.drawImage(img, c * CW, state.row * CH, CW, CH, off.x, off.y, CW, CH);
    }}
    const foot = document.createElement("div");
    foot.className = "thumb-foot";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = state.enabled[state.row][c];
    cb.addEventListener("click", (e) => e.stopPropagation());
    cb.addEventListener("change", () => {{
      state.enabled[state.row][c] = cb.checked;
      card.classList.toggle("disabled", !cb.checked);
    }});
    const lbl = document.createElement("span");
    lbl.textContent = `#${{c}}`;
    foot.appendChild(cb);
    foot.appendChild(lbl);
    card.appendChild(tc);
    card.appendChild(foot);
    card.addEventListener("click", () => {{
      state.frame = c;
      state.playing = false;
      document.getElementById("btnPlay").textContent = "Play (Space)";
      syncOffsetInputs();
      buildStrip();
    }});
    frameStrip.appendChild(card);
  }}
}}

function drawInspector() {{
  const z = state.zoom;
  const w = Math.max(128, CW * z);
  const h = Math.max(128, CH * z);
  if (inspectCanvas.width !== w || inspectCanvas.height !== h) {{
    inspectCanvas.width = w;
    inspectCanvas.height = h;
  }}
  drawBackdrop(ictx, w, h);
  ictx.imageSmoothingEnabled = !state.pixelated;
  const ox = Math.floor((w - CW * z) / 2);
  const oy = Math.floor((h - CH * z) / 2);

  if (img.complete && img.naturalWidth > 0) {{
    if (state.onion) {{
      const list = enabledFrames(state.row);
      const pos = list.indexOf(state.frame);
      const prevC = list[(pos - 1 + list.length) % list.length];
      if (prevC !== state.frame) {{
        const poff = state.offsets[state.row][prevC];
        ictx.save();
        ictx.globalAlpha = 0.35;
        ictx.drawImage(img, prevC * CW, state.row * CH, CW, CH, ox + poff.x * z, oy + poff.y * z, CW * z, CH * z);
        ictx.restore();
      }}
    }}
    const off = state.offsets[state.row][state.frame];
    ictx.drawImage(img, state.frame * CW, state.row * CH, CW, CH, ox + off.x * z, oy + off.y * z, CW * z, CH * z);
  }}

  if (state.guides) {{
    const ax = ox + Math.round(CW * (META.anchor_x_ratio ?? 0.5) * z);
    const fy = oy + Math.round(CH * (1 - (META.bottom_pad_ratio ?? 0)) * z);
    ictx.save();
    ictx.strokeStyle = "rgba(56, 217, 232, 0.65)";
    ictx.setLineDash([4, 4]);
    ictx.beginPath();
    ictx.moveTo(ax + 0.5, 0);
    ictx.lineTo(ax + 0.5, h);
    ictx.stroke();
    ictx.strokeStyle = "rgba(214, 178, 110, 0.8)";
    ictx.beginPath();
    ictx.moveTo(0, fy + 0.5);
    ictx.lineTo(w, fy + 0.5);
    ictx.stroke();
    ictx.restore();
  }}
}}

function findRowByNames(candidates, fallback) {{
  const lowerLabels = ROW_LABELS.map((s) => s.toLowerCase());
  const anim = META.animations || {{}};
  for (const name of candidates) {{
    const key = name.toLowerCase();
    for (const [k, v] of Object.entries(anim)) {{
      if (k.toLowerCase() === key && v >= 0 && v < ROWS) return v;
    }}
    const idx = lowerLabels.indexOf(key);
    if (idx >= 0) return idx;
  }}
  return Math.min(fallback, ROWS - 1);
}}

function resolveSandboxRow() {{
  if (actor.action === "death") return {{ row: findRowByNames(["death", "die"], Math.min(3, ROWS - 1)), flip: actor.facing < 0 }};
  if (actor.action === "attack") {{
    if (actor.facing < 0) {{
      const leftAtk = findRowByNames(["attack_left"], -1);
      if (leftAtk >= 0) return {{ row: leftAtk, flip: false }};
    }}
    return {{ row: findRowByNames(["attack_right", "attack", "atk"], Math.min(2, ROWS - 1)), flip: actor.facing < 0 }};
  }}
  const moving = Math.hypot(actor.vx, actor.vy) > 1;
  if (!moving) {{
    return {{ row: findRowByNames([`idle_${{actor.dir}}`, "idle_down", "idle"], 0), flip: actor.facing < 0 && state.sandboxMode === "sidescroller" }};
  }}
  if (state.sandboxMode === "topdown") {{
    const exact = findRowByNames([`walk_${{actor.dir}}`], -1);
    if (exact >= 0) return {{ row: exact, flip: false }};
    if (actor.dir === "left") {{
      const rightRow = findRowByNames(["walk_right", "walk"], Math.min(1, ROWS - 1));
      return {{ row: rightRow, flip: true }};
    }}
    return {{ row: findRowByNames(["walk_right", "walk_down", "walk"], Math.min(1, ROWS - 1)), flip: actor.facing < 0 }};
  }}
  return {{ row: findRowByNames(["walk", "walk_right", "run"], Math.min(1, ROWS - 1)), flip: actor.facing < 0 }};
}}

function stepSandbox(dt) {{
  const left = keys.has("KeyA") || keys.has("ArrowLeft");
  const right = keys.has("KeyD") || keys.has("ArrowRight");
  const up = keys.has("KeyW") || keys.has("ArrowUp");
  const down = keys.has("KeyS") || keys.has("ArrowDown");

  if (actor.action === "attack" || actor.action === "death") {{
    actor.actionTimer -= dt;
    if (actor.actionTimer <= 0 && actor.action === "attack") {{
      actor.action = "idle";
    }}
    actor.vx = 0;
    actor.vy = 0;
  }} else if (state.sandboxMode === "topdown") {{
    let dx = (right ? 1 : 0) - (left ? 1 : 0);
    let dy = (down ? 1 : 0) - (up ? 1 : 0);
    const len = Math.hypot(dx, dy);
    if (len > 0) {{
      dx /= len; dy /= len;
      if (Math.abs(dx) >= Math.abs(dy)) {{
        actor.dir = dx >= 0 ? "right" : "left";
        actor.facing = dx >= 0 ? 1 : -1;
      }} else {{
        actor.dir = dy >= 0 ? "down" : "up";
      }}
    }}
    actor.vx = dx * state.speed;
    actor.vy = dy * state.speed;
    actor.x = Math.max(36, Math.min(sandboxCanvas.width - 36, actor.x + actor.vx * dt));
    actor.y = Math.max(52, Math.min(sandboxCanvas.height - 24, actor.y + actor.vy * dt));
  }} else {{
    const dx = (right ? 1 : 0) - (left ? 1 : 0);
    if (dx !== 0) actor.facing = dx > 0 ? 1 : -1;
    actor.vx = dx * state.speed;
    actor.vy = 0;
    actor.groundScroll = (actor.groundScroll + actor.vx * dt) % 32;
    if (up && actor.jumpY === 0) actor.jumpVy = -260;
    actor.jumpVy += 720 * dt;
    actor.jumpY += actor.jumpVy * dt;
    if (actor.jumpY > 0) {{ actor.jumpY = 0; actor.jumpVy = 0; }}
    actor.x = sandboxCanvas.width * 0.5;
    actor.y = sandboxCanvas.height - 54;
  }}
  actor.animTime += dt;
}}

function drawSandbox() {{
  const w = sandboxCanvas.width;
  const h = sandboxCanvas.height;
  drawBackdrop(sctx, w, h);
  sctx.save();
  if (state.sandboxMode === "topdown") {{
    sctx.strokeStyle = "rgba(140, 112, 68, 0.22)";
    for (let x = 0; x < w; x += 32) {{ sctx.beginPath(); sctx.moveTo(x + 0.5, 0); sctx.lineTo(x + 0.5, h); sctx.stroke(); }}
    for (let y = 0; y < h; y += 32) {{ sctx.beginPath(); sctx.moveTo(0, y + 0.5); sctx.lineTo(w, y + 0.5); sctx.stroke(); }}
  }} else {{
    const gy = h - 54;
    sctx.fillStyle = "rgba(28, 31, 38, 0.85)";
    sctx.fillRect(0, gy, w, h - gy);
    sctx.strokeStyle = "rgba(214, 178, 110, 0.65)";
    sctx.beginPath(); sctx.moveTo(0, gy + 0.5); sctx.lineTo(w, gy + 0.5); sctx.stroke();
    sctx.strokeStyle = "rgba(56, 217, 232, 0.25)";
    for (let gx = -32 - Math.round(actor.groundScroll); gx < w + 32; gx += 32) {{
      sctx.beginPath(); sctx.moveTo(gx, gy); sctx.lineTo(gx - 10, h); sctx.stroke();
    }}
  }}
  sctx.restore();

  const resolved = resolveSandboxRow();
  const list = enabledFrames(resolved.row);
  let idx = Math.floor(actor.animTime * state.fps) % list.length;
  if (actor.action === "death") idx = Math.min(list.length - 1, Math.floor(actor.animTime * state.fps));
  const c = list[idx];
  const off = state.offsets[resolved.row][c];
  const sc = state.sandboxScale;
  const dw = CW * sc;
  const dh = CH * sc;
  const anchorX = CW * (META.anchor_x_ratio ?? 0.5) * sc;
  const footY = CH * (1 - (META.bottom_pad_ratio ?? 0)) * sc;

  sandboxStateBadge.textContent = `${{state.sandboxMode.toUpperCase()}} · ${{ROW_LABELS[resolved.row]}} #${{c}}`;

  if (img.complete && img.naturalWidth > 0) {{
    sctx.save();
    sctx.imageSmoothingEnabled = !state.pixelated;
    sctx.translate(Math.round(actor.x), Math.round(actor.y + actor.jumpY));
    if (resolved.flip) sctx.scale(-1, 1);
    sctx.drawImage(img, c * CW, resolved.row * CH, CW, CH, Math.round(-anchorX + off.x * sc), Math.round(-footY + off.y * sc), dw, dh);
    sctx.restore();
  }}
}}

function downloadBlob(blob, filename) {{
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}}

function computeExportData() {{
  const keptCounts = [];
  let maxCols = 1;
  for (let r = 0; r < ROWS; r++) {{
    const list = enabledFrames(r);
    keptCounts.push(list.length);
    if (list.length > maxCols) maxCols = list.length;
  }}
  const outMeta = {{
    ...META,
    cols: maxCols,
    rows: ROWS,
    row_frames: keptCounts,
  }};
  const diffOffsets = {{}};
  const excluded = {{}};
  for (let r = 0; r < ROWS; r++) {{
    for (let c = 0; c < ROW_FRAMES[r]; c++) {{
      const o = state.offsets[r][c];
      if (o.x !== 0 || o.y !== 0) diffOffsets[`${{r}}:${{c}}`] = [o.x, o.y];
      if (!state.enabled[r][c]) {{
        if (!excluded[r]) excluded[r] = [];
        excluded[r].push(c);
      }}
    }}
  }}
  return {{ outMeta, diffOffsets, excluded, maxCols }};
}}

document.getElementById("btnExportPng").addEventListener("click", () => {{
  const {{ maxCols }} = computeExportData();
  const canvas = document.createElement("canvas");
  canvas.width = maxCols * CW;
  canvas.height = ROWS * CH;
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  for (let r = 0; r < ROWS; r++) {{
    const list = enabledFrames(r);
    list.forEach((srcC, dstC) => {{
      const off = state.offsets[r][srcC];
      ctx.save();
      ctx.beginPath();
      ctx.rect(dstC * CW, r * CH, CW, CH);
      ctx.clip();
      ctx.drawImage(img, srcC * CW, r * CH, CW, CH, dstC * CW + off.x, r * CH + off.y, CW, CH);
      ctx.restore();
    }});
  }}
  canvas.toBlob((blob) => blob && downloadBlob(blob, "adjusted_sheet.png"), "image/png");
}});

document.getElementById("btnExportMeta").addEventListener("click", () => {{
  const {{ outMeta, diffOffsets }} = computeExportData();
  if (Object.keys(diffOffsets).length) outMeta.frame_offsets = diffOffsets;
  downloadBlob(new Blob([JSON.stringify(outMeta, null, 2) + "\\n"], {{ type: "application/json" }}), "adjusted_sheet.sheet.json");
}});

document.getElementById("btnExportOffsets").addEventListener("click", () => {{
  const {{ diffOffsets, excluded }} = computeExportData();
  const payload = {{ schema: 1, frame_offsets: diffOffsets, excluded_frames: excluded }};
  downloadBlob(new Blob([JSON.stringify(payload, null, 2) + "\\n"], {{ type: "application/json" }}), "offsets.json");
}});

function setSandboxMode(m) {{
  state.sandboxMode = m;
  document.getElementById("btnModeTopdown").classList.toggle("active", m === "topdown");
  document.getElementById("btnModeSide").classList.toggle("active", m === "sidescroller");
  actor.x = sandboxCanvas.width * 0.5;
  actor.y = m === "topdown" ? sandboxCanvas.height * 0.55 : sandboxCanvas.height - 54;
  actor.jumpY = 0; actor.jumpVy = 0;
}}
setSandboxMode(state.sandboxMode);

document.querySelectorAll("button[data-bg]").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    state.bgMode = btn.dataset.bg;
    document.querySelectorAll("button[data-bg]").forEach((b) => b.classList.toggle("active", b === btn));
  }});
}});
document.getElementById("bgCustom").addEventListener("input", (e) => {{
  state.bgCustom = e.target.value;
  state.bgMode = "custom";
  document.querySelectorAll("button[data-bg]").forEach((b) => b.classList.remove("active"));
}});
document.getElementById("btnModeTopdown").addEventListener("click", () => setSandboxMode("topdown"));
document.getElementById("btnModeSide").addEventListener("click", () => setSandboxMode("sidescroller"));
document.getElementById("sandboxScale").addEventListener("change", (e) => {{ state.sandboxScale = Number(e.target.value); }});
document.getElementById("speedSlider").addEventListener("input", (e) => {{
  state.speed = Number(e.target.value);
  document.getElementById("speedVal").textContent = String(state.speed);
}});
document.getElementById("btnTriggerAtk").addEventListener("click", () => {{
  actor.action = "attack"; actor.animTime = 0;
  const r = findRowByNames(["attack_right", "attack", "atk"], Math.min(2, ROWS - 1));
  actor.actionTimer = Math.max(0.25, enabledFrames(r).length / state.fps);
}});
document.getElementById("btnTriggerDeath").addEventListener("click", () => {{
  actor.action = "death"; actor.animTime = 0; actor.actionTimer = 999;
}});
document.getElementById("btnSandboxReset").addEventListener("click", () => {{
  actor.action = "idle"; actor.animTime = 0; setSandboxMode(state.sandboxMode);
}});

rowSelect.addEventListener("change", () => {{
  state.row = Number(rowSelect.value);
  state.frame = 0;
  syncOffsetInputs();
  buildStrip();
}});
document.getElementById("btnPlay").addEventListener("click", () => {{
  state.playing = !state.playing;
  document.getElementById("btnPlay").textContent = state.playing ? "Pause (Space)" : "Play (Space)";
}});
function stepInspector(delta) {{
  state.playing = false;
  document.getElementById("btnPlay").textContent = "Play (Space)";
  const count = ROW_FRAMES[state.row];
  state.frame = (state.frame + delta + count) % count;
  syncOffsetInputs();
  buildStrip();
}}
document.getElementById("btnPrev").addEventListener("click", () => stepInspector(-1));
document.getElementById("btnNext").addEventListener("click", () => stepInspector(1));
fpsSlider.addEventListener("input", () => {{ state.fps = Number(fpsSlider.value); fpsVal.textContent = String(state.fps); }});
document.getElementById("zoomSelect").addEventListener("change", (e) => {{ state.zoom = Number(e.target.value); }});
document.getElementById("chkPixel").addEventListener("change", (e) => {{ state.pixelated = e.target.checked; }});
document.getElementById("chkOnion").addEventListener("change", (e) => {{ state.onion = e.target.checked; }});
document.getElementById("chkGuides").addEventListener("change", (e) => {{ state.guides = e.target.checked; }});

function nudgeOffset(dx, dy) {{
  const off = state.offsets[state.row][state.frame];
  off.x += dx;
  off.y += dy;
  syncOffsetInputs();
  buildStrip();
}}
offXInput.addEventListener("change", () => {{ state.offsets[state.row][state.frame].x = Number(offXInput.value) || 0; syncOffsetInputs(); buildStrip(); }});
offYInput.addEventListener("change", () => {{ state.offsets[state.row][state.frame].y = Number(offYInput.value) || 0; syncOffsetInputs(); buildStrip(); }});
document.getElementById("btnNudgeL").addEventListener("click", () => nudgeOffset(-1, 0));
document.getElementById("btnNudgeR").addEventListener("click", () => nudgeOffset(1, 0));
document.getElementById("btnNudgeU").addEventListener("click", () => nudgeOffset(0, -1));
document.getElementById("btnNudgeD").addEventListener("click", () => nudgeOffset(0, 1));
document.getElementById("btnResetFrame").addEventListener("click", () => {{ state.offsets[state.row][state.frame] = {{ x: 0, y: 0 }}; syncOffsetInputs(); buildStrip(); }});
document.getElementById("btnResetAll").addEventListener("click", () => {{
  for (let r = 0; r < ROWS; r++) for (let c = 0; c < ROW_FRAMES[r]; c++) {{
    state.offsets[r][c] = {{ x: 0, y: 0 }};
    state.enabled[r][c] = true;
  }}
  syncOffsetInputs();
  buildStrip();
}});

window.addEventListener("keydown", (e) => {{
  if (e.target && ["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)) return;
  if (e.shiftKey && e.code.startsWith("Arrow")) {{
    e.preventDefault();
    if (e.code === "ArrowLeft") nudgeOffset(-1, 0);
    if (e.code === "ArrowRight") nudgeOffset(1, 0);
    if (e.code === "ArrowUp") nudgeOffset(0, -1);
    if (e.code === "ArrowDown") nudgeOffset(0, 1);
    return;
  }}
  if (e.code === "KeyO") {{
    state.onion = !state.onion;
    document.getElementById("chkOnion").checked = state.onion;
    return;
  }}
  if (e.code === "Space") {{
    e.preventDefault();
    state.playing = !state.playing;
    document.getElementById("btnPlay").textContent = state.playing ? "Pause (Space)" : "Play (Space)";
    return;
  }}
  if (e.code === "KeyJ") {{
    document.getElementById("btnTriggerAtk").click();
    return;
  }}
  if (e.code === "KeyK") {{
    document.getElementById("btnTriggerDeath").click();
    return;
  }}
  keys.add(e.code);
}});
window.addEventListener("keyup", (e) => {{ keys.delete(e.code); }});

let lastTs = performance.now();
let inspectAcc = 0;
function loop(ts) {{
  const dt = Math.min(0.1, (ts - lastTs) / 1000);
  lastTs = ts;
  if (state.playing) {{
    inspectAcc += dt;
    const step = 1 / Math.max(1, state.fps);
    if (inspectAcc >= step) {{
      inspectAcc %= step;
      const list = enabledFrames(state.row);
      const pos = list.indexOf(state.frame);
      state.frame = list[(pos + 1) % list.length];
      syncOffsetInputs();
      const cards = frameStrip.children;
      for (let i = 0; i < cards.length; i++) cards[i].classList.toggle("selected", i === state.frame);
    }}
  }}
  stepSandbox(dt);
  drawInspector();
  drawSandbox();
  requestAnimationFrame(loop);
}}

img.onload = () => {{
  syncOffsetInputs();
  buildStrip();
  requestAnimationFrame(loop);
}};
</script>
</body>
</html>
"""
