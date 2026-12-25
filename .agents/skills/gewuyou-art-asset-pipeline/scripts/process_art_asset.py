#!/usr/bin/env python3
"""Product-neutral post-processor for green-screen 2D game art assets, 9-slice UI frames, and sprite sheets."""

from __future__ import annotations

import argparse
import colorsys
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Iterable, Tuple

from PIL import Image, ImageDraw, ImageFont

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from sprite_workbench_html import render_workbench_html  # noqa: E402


def parse_rgb(spec: str) -> Tuple[int, int, int]:
    parts = [int(p.strip()) for p in spec.split(",")]
    if len(parts) != 3 or any(p < 0 or p > 255 for p in parts):
        raise ValueError(f"Expected R,G,B integers in 0..255, got: {spec!r}")
    return (parts[0], parts[1], parts[2])


def _is_chroma_pixel(r: int, g: int, b: int, key_color: str) -> bool:
    if key_color == "magenta":
        return r > 180 and b > 180 and g < 90
    return g > 180 and r < 90 and b < 90


def extract_chroma_region(img: Image.Image, key_color: str = "green") -> Image.Image:
    """If the input is a padded UI/lightbox capture around a flat chroma canvas, crop to the key screen."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    px = rgb.load()

    corners = [px[4, 4], px[w - 5, 4], px[4, h - 5], px[w - 5, h - 5]]
    if sum(1 for r, g, b in corners if _is_chroma_pixel(r, g, b, key_color)) >= 3:
        return rgb

    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if _is_chroma_pixel(r, g, b, key_color):
                minx = min(minx, x)
                miny = min(miny, y)
                maxx = max(maxx, x)
                maxy = max(maxy, y)
    if maxx <= minx or maxy <= miny:
        return rgb
    return rgb.crop((minx + 2, miny + 2, maxx - 1, maxy - 1))


def chroma_key_and_despill(
    img: Image.Image,
    key_threshold_low: float = 28.0,
    key_threshold_high: float = 95.0,
    despill_strength: float = 1.0,
    key_color: str = "green",
) -> Image.Image:
    """
    Remove flat #00FF00 (green) or #FF00FF (magenta) chroma background while preserving subject hues.

    - Green key: g - max(r, b) protects neon cyan (#00F0FF where b ~ g >> r).
    - Magenta key: min(r, b) - g protects pure red, pure blue, and pure green subjects.
    """
    rgb = img.convert("RGB")
    w, h = rgb.size
    rgba = Image.new("RGBA", (w, h))
    src = rgb.load()
    dst = rgba.load()

    span = max(1.0, key_threshold_high - key_threshold_low)
    for y in range(h):
        for x in range(w):
            r, g, b = src[x, y]
            excess = float(min(r, b) - g) if key_color == "magenta" else float(g - max(r, b))
            if excess <= key_threshold_low:
                alpha = 255
            elif excess >= key_threshold_high:
                alpha = 0
            else:
                alpha = int(round(255.0 * (1.0 - (excess - key_threshold_low) / span)))

            if alpha == 0:
                dst[x, y] = (0, 0, 0, 0)
                continue

            if excess > 8.0:
                if key_color == "magenta":
                    shift = int(round(despill_strength * excess))
                    dst[x, y] = (max(g, r - shift), g, max(g, b - shift), alpha)
                else:
                    limit = int(round(max(r, b) + (1.0 - despill_strength) * (g - max(r, b))))
                    dst[x, y] = (r, min(g, limit), b, alpha)
            else:
                dst[x, y] = (r, g, b, alpha)

    return rgba


def alpha_bleed(rgba: Image.Image, iterations: int = 2) -> Image.Image:
    """Extend edge RGB values into adjacent alpha==0 pixels to avoid dark/chroma halos under bilinear filtering."""
    if iterations <= 0:
        return rgba
    out = rgba.copy()
    w, h = out.size
    px = out.load()
    known = [[px[x, y][3] > 0 for x in range(w)] for y in range(h)]

    for _ in range(iterations):
        updates: list[Tuple[int, int, int, int, int]] = []
        for y in range(h):
            for x in range(w):
                if known[y][x]:
                    continue
                sr = sg = sb = cnt = 0
                for dy in (-1, 0, 1):
                    ny = y + dy
                    if ny < 0 or ny >= h:
                        continue
                    for dx in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        nx = x + dx
                        if 0 <= nx < w and known[ny][nx]:
                            r, g, b, _ = px[nx, ny]
                            sr += r
                            sg += g
                            sb += b
                            cnt += 1
                if cnt > 0:
                    updates.append((x, y, int(round(sr / cnt)), int(round(sg / cnt)), int(round(sb / cnt))))
        if not updates:
            break
        for x, y, nr, ng, nb in updates:
            px[x, y] = (nr, ng, nb, 0)
            known[y][x] = True

    return out


def remove_isolated_corner_watermark(rgba: Image.Image, corner_frac: float = 0.08) -> Image.Image:
    """Clear small disconnected pixels in the bottom-right corner if isolated from the main silhouette."""
    w, h = rgba.size
    px = rgba.load()
    cw = max(1, int(w * corner_frac))
    ch = max(1, int(h * corner_frac))
    x0 = w - cw
    y0 = h - ch
    connected = any(y0 - 2 >= 0 and px[x, y0 - 2][3] > 20 for x in range(max(0, x0 - 2), w)) or any(
        x0 - 2 >= 0 and px[x0 - 2, y][3] > 20 for y in range(max(0, y0 - 2), h)
    )
    if not connected:
        for y in range(y0, h):
            for x in range(x0, w):
                px[x, y] = (0, 0, 0, 0)
    return rgba


def tight_alpha_bbox(rgba: Image.Image, alpha_cutoff: int = 16) -> Tuple[int, int, int, int] | None:
    w, h = rgba.size
    px = rgba.load()
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            if px[x, y][3] > alpha_cutoff:
                minx = min(minx, x)
                miny = min(miny, y)
                maxx = max(maxx, x)
                maxy = max(maxy, y)
    if maxx < minx or maxy < miny:
        return None
    return (minx, miny, maxx + 1, maxy + 1)


def process_sprite(
    raw_path: Path,
    out_path: Path,
    target_height: int,
    pad: int = 4,
    key_low: float = 28.0,
    key_high: float = 95.0,
    key_color: str = "green",
    bleed_px: int = 2,
) -> Image.Image:
    raw = Image.open(raw_path)
    region = extract_chroma_region(raw, key_color=key_color)
    rgba = chroma_key_and_despill(region, key_threshold_low=key_low, key_threshold_high=key_high, key_color=key_color)
    rgba = remove_isolated_corner_watermark(rgba)

    bbox = tight_alpha_bbox(rgba, alpha_cutoff=18)
    if bbox is None:
        raise RuntimeError(f"No opaque foreground pixels found in {raw_path}")

    cropped = rgba.crop(bbox)
    cw, ch = cropped.size
    scale = float(target_height) / float(ch)
    new_w = max(1, int(round(cw * scale)))
    new_h = max(1, int(round(ch * scale)))
    resized = cropped.resize((new_w, new_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (new_w + pad * 2, new_h + pad * 2), (0, 0, 0, 0))
    canvas.paste(resized, (pad, pad))
    canvas = alpha_bleed(canvas, iterations=bleed_px)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return canvas


def process_ui_frame(
    raw_path: Path,
    out_path: Path,
    size: int = 68,
    symmetrize: bool = True,
    key_low: float = 28.0,
    key_high: float = 95.0,
    key_color: str = "green",
    bleed_px: int = 2,
) -> Image.Image:
    raw = Image.open(raw_path)
    region = extract_chroma_region(raw, key_color=key_color)
    rgba = chroma_key_and_despill(region, key_threshold_low=key_low, key_threshold_high=key_high, key_color=key_color)
    rgba = remove_isolated_corner_watermark(rgba)

    bbox = tight_alpha_bbox(rgba, alpha_cutoff=18)
    if bbox is None:
        raise RuntimeError(f"No opaque foreground pixels found in {raw_path}")

    cropped = rgba.crop(bbox)
    resized = cropped.resize((size, size), Image.Resampling.LANCZOS)

    if symmetrize:
        half = size // 2
        tl = resized.crop((0, 0, half, half))
        sym = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        sym.paste(tl, (0, 0))
        sym.paste(tl.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (size - half, 0))
        sym.paste(tl.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (0, size - half))
        sym.paste(tl.transpose(Image.Transpose.ROTATE_180), (size - half, size - half))
        resized = sym

    resized = alpha_bleed(resized, iterations=bleed_px)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    resized.save(out_path)
    return resized


def recolor_faction(rgba: Image.Image, team_rgb: Tuple[int, int, int]) -> Image.Image:
    """Remap cyan neon glow accents and subtly tint non-glow armor toward team_rgb for review previews."""
    tr, tg, tb = [c / 255.0 for c in team_rgb]
    team_h, team_s, _ = colorsys.rgb_to_hsv(tr, tg, tb)
    steel_r = 0.14 * 0.55 + tr * 0.45
    steel_g = 0.17 * 0.55 + tg * 0.45
    steel_b = 0.22 * 0.55 + tb * 0.45

    out = Image.new("RGBA", rgba.size)
    src = rgba.load()
    dst = out.load()
    w, h = rgba.size

    for y in range(h):
        for x in range(w):
            r8, g8, b8, a = src[x, y]
            if a == 0:
                dst[x, y] = (0, 0, 0, 0)
                continue
            r, g, b = r8 / 255.0, g8 / 255.0, b8 / 255.0
            hv, sv, vv = colorsys.rgb_to_hsv(r, g, b)

            glow_w = 0.0
            if 0.42 <= hv <= 0.64 and sv >= 0.22 and vv >= 0.20:
                hue_w = max(0.0, min(1.0, 1.35 - abs(hv - 0.52) / 0.12))
                sat_w = max(0.0, min(1.0, (sv - 0.20) / 0.30))
                glow_w = hue_w * sat_w
            elif vv > 0.82 and (b + g) > (2.0 * r + 0.16):
                glow_w = 0.85

            if glow_w > 0.01:
                new_s = sv * (1.0 - glow_w) + max(sv, team_s * 0.96) * glow_w
                new_v = min(1.0, vv * (1.0 + 0.10 * glow_w))
                rr, gg, bb = colorsys.hsv_to_rgb(team_h, new_s, new_v)
                nr = r * (1.0 - glow_w) + rr * glow_w
                ng = g * (1.0 - glow_w) + gg * glow_w
                nb = b * (1.0 - glow_w) + bb * glow_w
            else:
                nr, ng, nb = r, g, b

            armor_w = 1.0 - glow_w
            if armor_w > 0.01:
                tint_amt = (0.14 if vv < 0.35 else 0.26) * armor_w
                nr = nr * (1.0 - tint_amt) + steel_r * tint_amt
                ng = ng * (1.0 - tint_amt) + steel_g * tint_amt
                nb = nb * (1.0 - tint_amt) + steel_b * tint_amt

            dst[x, y] = (
                max(0, min(255, int(round(nr * 255)))),
                max(0, min(255, int(round(ng * 255)))),
                max(0, min(255, int(round(nb * 255)))),
                a,
            )
    return out


def find_valley_split(counts: list[int], target: int, radius: int) -> int:
    """Find the center of the lowest-density gap near target within [target - radius, target + radius]."""
    lo = max(1, target - radius)
    hi = min(len(counts) - 2, target + radius)
    if lo > hi:
        return max(1, min(len(counts) - 1, target))
    min_val = min(counts[lo : hi + 1])
    best_run_start = lo
    best_run_len = 0
    cur_start = -1
    for i in range(lo, hi + 1):
        if counts[i] <= min_val + 2:
            if cur_start < 0:
                cur_start = i
        elif cur_start >= 0:
            if i - cur_start > best_run_len:
                best_run_len = i - cur_start
                best_run_start = cur_start
            cur_start = -1
    if cur_start >= 0 and (hi + 1 - cur_start) > best_run_len:
        best_run_len = hi + 1 - cur_start
        best_run_start = cur_start
    return best_run_start + best_run_len // 2 if best_run_len > 0 else target


def strip_border_specks(cell: Image.Image, alpha_cutoff: int = 24) -> Image.Image:
    """Zero out tiny isolated compression/chroma specks (<=1 opaque neighbor) inside a sliced cell."""
    w, h = cell.size
    px = cell.load()
    to_clear = []
    for y in range(h):
        for x in range(w):
            if px[x, y][3] <= alpha_cutoff:
                continue
            neighbors = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and px[nx, ny][3] > alpha_cutoff:
                        neighbors += 1
            if neighbors <= 1:
                to_clear.append((x, y))
    for x, y in to_clear:
        px[x, y] = (0, 0, 0, 0)
    return cell


def anchor_x_of_frame(frame: Image.Image, row_idx: int, rows: int, anchor_mode: str) -> float:
    """Compute horizontal alignment pivot: torso/pelvis center-of-mass for upright grounded rows, center otherwise."""
    w, h = frame.size
    if anchor_mode == "center" or row_idx >= max(1, rows - 1) or h < 8:
        return w * 0.5
    px = frame.load()
    y_start = int(h * 0.18)
    y_end = max(y_start + 1, int(h * 0.62))
    total_x = 0
    count = 0
    for y in range(y_start, y_end):
        for x in range(w):
            if px[x, y][3] > 28:
                total_x += x
                count += 1
    if count > 0:
        return float(total_x) / float(count)
    for y in range(h):
        for x in range(w):
            if px[x, y][3] > 28:
                total_x += x
                count += 1
    return float(total_x) / float(count) if count > 0 else w * 0.5


def row_frame_count(meta: dict, row_idx: int) -> int:
    """Return valid frame count for a sheet row, honoring optional row_frames metadata."""
    cols = max(1, int(meta.get("cols", 1)))
    rf = meta.get("row_frames")
    if isinstance(rf, list) and 0 <= row_idx < len(rf):
        return max(1, min(cols, int(rf[row_idx])))
    return cols


def measure_row_torso_jitter(sheet: Image.Image, meta: dict, row_idx: int = 1) -> float:
    """Return max horizontal torso-centroid drift (px) across valid frames of a sheet row."""
    cols = row_frame_count(meta, row_idx)
    cw = int(meta["cell_width"])
    ch = int(meta["cell_height"])
    anchor_x = cw * float(meta.get("anchor_x_ratio", 0.5))
    y_start = int(ch * 0.18)
    y_end = max(y_start + 1, int(ch * 0.62))
    offsets: list[float] = []
    for c in range(cols):
        cell = sheet.crop((c * cw, row_idx * ch, (c + 1) * cw, (row_idx + 1) * ch))
        px = cell.load()
        xs = [x for y in range(y_start, y_end) for x in range(cw) if px[x, y][3] > 28]
        cx = (float(sum(xs)) / float(len(xs))) if xs else anchor_x
        offsets.append(cx - anchor_x)
    return (max(offsets) - min(offsets)) if offsets else 0.0


def _clear_strict_grid_dividers(raw_rgb: Image.Image, cols: int, rows: int, key_color: str = "green") -> Image.Image:
    """Erase thin 1-4px grid divider lines in gutters near exact col/row boundaries before chroma-keying."""
    w, h = raw_rgb.size
    out = raw_rgb.copy()
    px = out.load()
    fill = (255, 0, 255) if key_color == "magenta" else (0, 255, 0)

    def is_bg_or_dark(r: int, g: int, b: int) -> bool:
        if _is_chroma_pixel(r, g, b, key_color):
            return True
        if key_color == "magenta":
            excess = min(r, b) - g
        else:
            excess = g - max(r, b)
        return excess > 30 or (r < 60 and g < 60 and b < 60)

    def is_gutter_col(x: int) -> bool:
        if not (0 <= x < w):
            return False
        bg_count = sum(1 for y in range(h) if is_bg_or_dark(*px[x, y]))
        return bg_count >= h * 0.90

    def is_gutter_row(y: int) -> bool:
        if not (0 <= y < h):
            return False
        bg_count = sum(1 for x in range(w) if is_bg_or_dark(*px[x, y]))
        return bg_count >= w * 0.90

    for c in range(1, cols):
        tx = int(round(w * c / cols))
        for x in range(max(0, tx - 6), min(w, tx + 7)):
            dark_cnt = sum(1 for y in range(h) if max(px[x, y]) < 60)
            bg_cnt = sum(1 for y in range(h) if is_bg_or_dark(*px[x, y]))
            if dark_cnt >= h * 0.50 and bg_cnt >= h * 0.85 and (is_gutter_col(x - 3) or is_gutter_col(x + 3)):
                for y in range(h):
                    if max(px[x, y]) < 75 or is_bg_or_dark(*px[x, y]):
                        px[x, y] = fill

    for r in range(1, rows):
        ty = int(round(h * r / rows))
        for y in range(max(0, ty - 6), min(h, ty + 7)):
            dark_cnt = sum(1 for x in range(w) if max(px[x, y]) < 60)
            bg_cnt = sum(1 for x in range(w) if is_bg_or_dark(*px[x, y]))
            if dark_cnt >= w * 0.50 and bg_cnt >= w * 0.85 and (is_gutter_row(y - 3) or is_gutter_row(y + 3)):
                for x in range(w):
                    if max(px[x, y]) < 75 or is_bg_or_dark(*px[x, y]):
                        px[x, y] = fill

    return out


def _estimate_core_body_height(frame: Image.Image) -> int:
    """Estimate upright torso-to-foot height ignoring thin weapon/effect spikes."""
    w, h = frame.size
    px = frame.load()
    row_widths: list[int] = []
    for y in range(h):
        xs = [x for x in range(w) if px[x, y][3] > 28]
        row_widths.append((xs[-1] - xs[0] + 1) if xs else 0)
    max_w = max(row_widths) if row_widths else 0
    if max_w <= 0:
        return max(1, h)
    min_core_w = max(4, int(round(max_w * 0.22)))
    core_ys = [y for y, rw in enumerate(row_widths) if rw >= min_core_w]
    if not core_ys:
        return max(1, h)
    return max(1, core_ys[-1] - core_ys[0] + 1)


def measure_walk_gait(
    sheet: Image.Image,
    meta: dict,
    row_idx: int = 1,
    *,
    max_torso_jitter: float = 3.0,
    min_span_range: int = 25,
    min_adj_diff: float = 0.40,
    max_head_bob: float = 10.0,
    max_leg_lum_flips: int = 2,
    lum_deadzone: float = 6.0,
) -> dict:
    """Audit a grounded bipedal walk row for torso stability, head bob, stride range, anti-strobe, and alternation."""
    n = row_frame_count(meta, row_idx)
    cw = int(meta["cell_width"])
    ch = int(meta["cell_height"])
    torso_jitter_px = measure_row_torso_jitter(sheet, meta, row_idx)

    leg_spans: list[int] = []
    frame_legs: list[Tuple[int, Image.Image] | None] = []
    leg_y0s: list[int] = []
    head_ys: list[int] = []
    front_minus_back_lum: list[float] = []
    for c in range(n):
        cell = sheet.crop((c * cw, row_idx * ch, (c + 1) * cw, (row_idx + 1) * ch)).convert("RGBA")
        alpha = cell.getchannel("A")
        bbox = alpha.getbbox()
        if bbox is None:
            leg_spans.append(0)
            frame_legs.append(None)
            front_minus_back_lum.append(0.0)
            continue
        x0, y0, x1, y1 = bbox
        head_ys.append(y0)
        leg_y0 = y0 + int((y1 - y0) * 0.62)
        lb = alpha.crop((0, leg_y0, cw, y1)).getbbox()
        leg_spans.append((lb[2] - lb[0]) if lb else 0)
        frame_legs.append((leg_y0, alpha))
        leg_y0s.append(leg_y0)

        cx = 0.5 * (x0 + x1)
        px = cell.load()
        back_lums: list[float] = []
        front_lums: list[float] = []
        for y in range(leg_y0, y1):
            for x in range(cw):
                r, g, b, a = px[x, y]
                if a > 40:
                    lum = 0.299 * r + 0.587 * g + 0.114 * b
                    if x < cx - 4.0:
                        back_lums.append(lum)
                    elif x > cx + 4.0:
                        front_lums.append(lum)
        if back_lums and front_lums:
            diff_lum = (sum(front_lums) / len(front_lums)) - (sum(back_lums) / len(back_lums))
        else:
            diff_lum = 0.0
        front_minus_back_lum.append(round(diff_lum, 1))

    y_min = min(leg_y0s) if leg_y0s else ch
    leg_masks: list[list[bool]] = []
    for entry in frame_legs:
        if entry is None:
            leg_masks.append([False] * (max(0, ch - y_min) * cw))
            continue
        frame_leg_y0, alpha = entry
        apx = alpha.load()
        leg_masks.append([y >= frame_leg_y0 and apx[x, y] > 32 for y in range(y_min, ch) for x in range(cw)])

    span_range = (max(leg_spans) - min(leg_spans)) if leg_spans else 0
    head_bob_range = (max(head_ys) - min(head_ys)) if head_ys else 0
    adj_diffs: list[float] = []
    for i in range(n):
        m1 = leg_masks[i]
        m2 = leg_masks[(i + 1) % n]
        inter = sum(1 for a, b in zip(m1, m2) if a and b)
        union = sum(1 for a, b in zip(m1, m2) if a or b)
        adj_diffs.append(1.0 - (float(inter) / float(union) if union else 1.0))

    mean_adj_diff = sum(adj_diffs) / float(max(1, len(adj_diffs)))

    # Cyclic luminance polarity flips: genuine 2-step alternation flips at most twice (+ -> - -> +).
    lum_signs = [1 if v >= lum_deadzone else (-1 if v <= -lum_deadzone else 0) for v in front_minus_back_lum]
    nonzero_signs = [s for s in lum_signs if s != 0]
    leg_lum_sign_flips = 0
    if len(nonzero_signs) >= 2:
        for i in range(len(nonzero_signs)):
            if nonzero_signs[i] != nonzero_signs[(i + 1) % len(nonzero_signs)]:
                leg_lum_sign_flips += 1

    # Cyclic wide-stride / narrow-passing alternation: expect at least 2 wide and 2 narrow runs
    has_alternation = False
    if n >= 4 and span_range >= min_span_range:
        lo, hi = min(leg_spans), max(leg_spans)
        mid = 0.5 * (lo + hi)
        margin = 0.15 * float(hi - lo)
        tags = ["W" if s >= mid + margin else ("N" if s <= mid - margin else "M") for s in leg_spans]
        wn = [t for t in tags if t in ("W", "N")]
        runs: list[str] = []
        for t in wn:
            if not runs or runs[-1] != t:
                runs.append(t)
        if len(runs) >= 2 and runs[0] == runs[-1]:
            runs.pop()
        has_alternation = runs.count("W") >= 2 and runs.count("N") >= 2

    failures: list[str] = []
    if torso_jitter_px > max_torso_jitter:
        failures.append(f"torso_jitter_px={torso_jitter_px:.2f} > {max_torso_jitter:.2f}")
    if head_bob_range > max_head_bob:
        failures.append(f"head_bob_range_px={head_bob_range} > {max_head_bob:.1f}")
    if span_range < min_span_range:
        failures.append(f"leg_span_range_px={span_range} < {min_span_range}")
    if mean_adj_diff < min_adj_diff:
        failures.append(f"mean_adj_leg_diff={mean_adj_diff:.3f} < {min_adj_diff:.3f}")
    if leg_lum_sign_flips > max_leg_lum_flips:
        failures.append(f"leg_lum_sign_flips={leg_lum_sign_flips} > {max_leg_lum_flips} (lum={front_minus_back_lum})")
    if not has_alternation:
        failures.append(f"missing_wide_narrow_stride_alternation(spans={leg_spans})")

    return {
        "row_index": row_idx,
        "frame_count": n,
        "torso_jitter_px": round(torso_jitter_px, 2),
        "head_ys_px": head_ys,
        "head_bob_range_px": head_bob_range,
        "leg_spans_px": leg_spans,
        "leg_span_range_px": span_range,
        "front_minus_back_lum": front_minus_back_lum,
        "leg_lum_sign_flips": leg_lum_sign_flips,
        "adj_leg_diffs": [round(d, 3) for d in adj_diffs],
        "mean_adj_leg_diff": round(mean_adj_diff, 3),
        "has_stride_alternation": has_alternation,
        "passed": len(failures) == 0,
        "failures": failures,
    }


def _pack_sheet_rows(
    scaled_cells: list[list[Tuple[Image.Image, float]]],
    *,
    out_png: Path,
    out_meta: Path | None,
    target_standing_height: int,
    anchor_mode: str,
    pad_x: int,
    pad_top: int,
    pad_bottom: int,
    bleed_px: int,
) -> Tuple[Image.Image, dict]:
    rows = len(scaled_cells)
    row_frames = [len(row) for row in scaled_cells]
    cols = max(row_frames) if row_frames else 1
    max_left = 0.0
    max_right = 0.0
    max_h = 0
    for row in scaled_cells:
        for res, ax in row:
            nw, nh = res.size
            max_left = max(max_left, ax)
            max_right = max(max_right, nw - ax)
            max_h = max(max_h, nh)

    anchor_offset_x = int(math.ceil(max_left)) + pad_x
    cell_w = anchor_offset_x + int(math.ceil(max_right)) + pad_x
    cell_h = max_h + pad_top + pad_bottom

    sheet = Image.new("RGBA", (cell_w * cols, cell_h * rows), (0, 0, 0, 0))
    for r, row in enumerate(scaled_cells):
        for c, (frame, ax) in enumerate(row):
            fw, fh = frame.size
            dx = c * cell_w + int(round(anchor_offset_x - ax))
            if anchor_mode == "center":
                dy = r * cell_h + (cell_h - fh) // 2
            else:
                dy = r * cell_h + (cell_h - pad_bottom - fh)
            sheet.paste(frame, (dx, dy))

    sheet = alpha_bleed(sheet, iterations=bleed_px)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    meta: dict = {
        "cols": cols,
        "rows": rows,
        "cell_width": cell_w,
        "cell_height": cell_h,
        "standing_height_ratio": round(float(target_standing_height) / float(cell_h), 6),
        "bottom_pad_ratio": round(float(pad_bottom) / float(cell_h), 6) if anchor_mode != "center" else 0.0,
        "anchor_x_ratio": round(float(anchor_offset_x) / float(cell_w), 6),
        "anchor_mode": anchor_mode,
        "animations": {"idle": 0, "walk": 1, "attack": 2, "death": 3} if rows >= 4 else {},
    }
    if any(count != cols for count in row_frames):
        meta["row_frames"] = row_frames
    if out_meta is not None:
        out_meta.parent.mkdir(parents=True, exist_ok=True)
        out_meta.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return sheet, meta


def _slice_chroma_grid(
    raw_path: Path,
    cols: int,
    rows: int,
    *,
    key_low: float = 34.0,
    key_high: float = 96.0,
    key_color: str = "green",
) -> list[Image.Image]:
    """Chroma-key a grid image, clear strict gutter dividers, and slice row-major tight-cropped frames."""
    raw = _clear_strict_grid_dividers(Image.open(raw_path).convert("RGB"), cols, rows, key_color=key_color)
    rgba = chroma_key_and_despill(raw, key_threshold_low=key_low, key_threshold_high=key_high, key_color=key_color)
    rgba = remove_isolated_corner_watermark(rgba)
    w, h = rgba.size
    px = rgba.load()

    row_counts = [sum(1 for x in range(w) if px[x, y][3] > 28) for y in range(h)]
    y_splits = [0]
    for r in range(1, rows):
        y_splits.append(find_valley_split(row_counts, int(round(h * r / rows)), max(4, int(h * 0.08))))
    y_splits.append(h)

    frames: list[Image.Image] = []
    for r in range(rows):
        y0, y1 = y_splits[r], y_splits[r + 1]
        col_counts = [sum(1 for y in range(y0, y1) if px[x, y][3] > 28) for x in range(w)]
        x_splits = [0]
        for c in range(1, cols):
            x_splits.append(find_valley_split(col_counts, int(round(w * c / cols)), max(4, int(w * 0.07))))
        x_splits.append(w)
        for c in range(cols):
            cell = rgba.crop((x_splits[c], y0, x_splits[c + 1], y1))
            cell = strip_border_specks(cell)
            bbox = tight_alpha_bbox(cell, alpha_cutoff=24)
            if bbox is None:
                raise RuntimeError(f"Empty frame at row={r} col={c} in {raw_path}")
            frames.append(cell.crop(bbox))
    return frames


def process_spritesheet(
    raw_path: Path,
    out_png: Path,
    out_meta: Path | None = None,
    target_standing_height: int = 144,
    cols: int = 4,
    rows: int = 4,
    anchor_mode: str = "foot",
    pad_x: int = 8,
    pad_top: int = 8,
    pad_bottom: int = 6,
    key_low: float = 34.0,
    key_high: float = 96.0,
    key_color: str = "green",
    bleed_px: int = 2,
) -> Tuple[Image.Image, dict]:
    """Slice a chroma-keyed sprite sheet along valleys, normalize upright height & anchors, and export metadata."""
    flat_frames = _slice_chroma_grid(
        raw_path, cols, rows, key_low=key_low, key_high=key_high, key_color=key_color
    )
    upright_rows = max(1, min(2, rows - 1)) if rows > 1 else 1
    cropped_cells = [flat_frames[r * cols : (r + 1) * cols] for r in range(rows)]
    upright_heights = sorted(
        im.size[1] for r in range(upright_rows) for im in cropped_cells[r]
    )
    h_ref = upright_heights[len(upright_heights) // 2]
    scale = float(target_standing_height) / float(max(1, h_ref))

    scaled_cells: list[list[Tuple[Image.Image, float]]] = []
    for r in range(rows):
        row_scaled: list[Tuple[Image.Image, float]] = []
        for im in cropped_cells[r]:
            nw = max(1, int(round(im.size[0] * scale)))
            nh = max(1, int(round(im.size[1] * scale)))
            res = im.resize((nw, nh), Image.Resampling.LANCZOS)
            ax = anchor_x_of_frame(res, r, rows, anchor_mode)
            row_scaled.append((res, ax))
        scaled_cells.append(row_scaled)

    return _pack_sheet_rows(
        scaled_cells,
        out_png=out_png,
        out_meta=out_meta,
        target_standing_height=target_standing_height,
        anchor_mode=anchor_mode,
        pad_x=pad_x,
        pad_top=pad_top,
        pad_bottom=pad_bottom,
        bleed_px=bleed_px,
    )


def splice_spritesheet_row(
    base_png: Path,
    base_meta_path: Path,
    strip_path: Path,
    out_png: Path,
    out_meta: Path | None = None,
    *,
    row_index: int = 1,
    strip_cols: int = 4,
    strip_rows: int = 2,
    target_standing_height: int | None = None,
    anchor_mode: str | None = None,
    strip_scale_ref: str = "auto",
    strip_height_mult: float = 1.0,
    pad_x: int = 8,
    pad_top: int = 8,
    pad_bottom: int = 6,
    key_low: float = 34.0,
    key_high: float = 96.0,
    key_color: str = "green",
    bleed_px: int = 2,
) -> Tuple[Image.Image, dict]:
    """Replace one action row in an existing sprite sheet with a sliced single-action multi-frame strip."""
    base_img = Image.open(base_png).convert("RGBA")
    base_meta = json.loads(base_meta_path.read_text(encoding="utf-8"))
    old_cw = int(base_meta["cell_width"])
    old_ch = int(base_meta["cell_height"])
    rows = int(base_meta["rows"])
    if not (0 <= row_index < rows):
        raise ValueError(f"row_index={row_index} out of bounds for rows={rows}")

    eff_anchor_mode = anchor_mode or str(base_meta.get("anchor_mode", "foot"))
    eff_standing_h = (
        int(target_standing_height)
        if target_standing_height is not None
        else max(1, int(round(old_ch * float(base_meta.get("standing_height_ratio", 1.0)))))
    )

    strip_frames = _slice_chroma_grid(
        strip_path, strip_cols, strip_rows, key_low=key_low, key_high=key_high, key_color=key_color
    )
    use_body_ref = strip_scale_ref == "body" or (strip_scale_ref == "auto" and row_index >= 2)
    bbox_heights = sorted(im.size[1] for im in strip_frames)
    h_bbox_ref = bbox_heights[len(bbox_heights) // 2]
    bbox_scale = float(eff_standing_h) / float(max(1, h_bbox_ref))

    if use_body_ref:
        body_heights = sorted(_estimate_core_body_height(im) for im in strip_frames)
        h_body_ref = body_heights[len(body_heights) // 2]
        raw_scale = float(eff_standing_h) / float(max(1, h_body_ref))
        # Bound deviation from bbox_scale so minor weapon/effect spikes do not distort character scale
        scale = max(bbox_scale * 0.85, min(bbox_scale * 1.28, raw_scale)) * strip_height_mult
    else:
        scale = bbox_scale * strip_height_mult

    new_row_scaled: list[Tuple[Image.Image, float]] = []
    for im in strip_frames:
        nw = max(1, int(round(im.size[0] * scale)))
        nh = max(1, int(round(im.size[1] * scale)))
        res = im.resize((nw, nh), Image.Resampling.LANCZOS)
        ax = anchor_x_of_frame(res, row_index, rows, eff_anchor_mode)
        new_row_scaled.append((res, ax))

    all_rows_scaled: list[list[Tuple[Image.Image, float]]] = []
    for r in range(rows):
        if r == row_index:
            all_rows_scaled.append(new_row_scaled)
            continue
        row_list: list[Tuple[Image.Image, float]] = []
        n_frames = row_frame_count(base_meta, r)
        for c in range(n_frames):
            cell = base_img.crop((c * old_cw, r * old_ch, (c + 1) * old_cw, (r + 1) * old_ch))
            bbox = tight_alpha_bbox(cell, alpha_cutoff=24)
            if bbox is None:
                continue
            cropped = cell.crop(bbox)
            ax = anchor_x_of_frame(cropped, r, rows, eff_anchor_mode)
            row_list.append((cropped, ax))
        if not row_list:
            raise RuntimeError(f"No non-empty existing frames preserved at row={r} in {base_png}")
        all_rows_scaled.append(row_list)

    return _pack_sheet_rows(
        all_rows_scaled,
        out_png=out_png,
        out_meta=out_meta,
        target_standing_height=eff_standing_h,
        anchor_mode=eff_anchor_mode,
        pad_x=pad_x,
        pad_top=pad_top,
        pad_bottom=pad_bottom,
        bleed_px=bleed_px,
    )


def export_sheet_gif(
    sheet: Image.Image,
    meta: dict,
    out_gif: Path,
    team_rgb: Tuple[int, int, int] = (57, 220, 235),
    row_labels: Iterable[str] = ("IDLE", "WALK", "ATTACK", "DEATH"),
) -> None:
    rows = meta["rows"]
    cw, ch = meta["cell_width"], meta["cell_height"]
    tinted = recolor_faction(sheet, team_rgb)

    preview_w = max(240, cw + 40)
    preview_h = ch + 48
    ground_y = preview_h - 14 - meta.get("bottom_pad_ratio", 0.0) * ch
    labels = list(row_labels)
    durations = [240, 120, 110, 260]
    frames: list[Image.Image] = []
    frame_durations: list[int] = []
    font = ImageFont.load_default()

    for r in range(rows):
        row_cols = row_frame_count(meta, r)
        repeats = 2 if r in (1, 2) else 1
        label = labels[r] if r < len(labels) else f"ROW{r}"
        dur = durations[r] if r < len(durations) else 180
        for _ in range(repeats):
            for c in range(row_cols):
                bg = Image.new("RGBA", (preview_w, preview_h), (14, 22, 33, 255))
                draw = ImageDraw.Draw(bg)
                draw.line([10, int(ground_y), preview_w - 10, int(ground_y)], fill=(*team_rgb, 160), width=2)
                cell = tinted.crop((c * cw, r * ch, (c + 1) * cw, (r + 1) * ch))
                bg.alpha_composite(cell, ((preview_w - cw) // 2, preview_h - 14 - ch))
                draw.text((12, 8), f"{label} [{c+1}/{row_cols}]", fill=(220, 240, 255, 255), font=font)
                frames.append(bg.convert("RGB"))
                frame_durations.append(dur)

    out_gif.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out_gif, save_all=True, append_images=frames[1:], duration=frame_durations, loop=0)


def export_walk_scroll_gif(
    sheet: Image.Image,
    meta: dict,
    out_gif: Path,
    *,
    row_idx: int = 1,
    fps: float = 9.0,
    render_height: int = 84,
    scroll_px_per_sec: float = 95.0,
    team_rgb: Tuple[int, int, int] = (57, 220, 235),
    cycles: int = 3,
) -> None:
    """Render a walk row marching over a scrolling tactical ground grid at realistic FPS and scale."""
    cw, ch = meta["cell_width"], meta["cell_height"]
    n = row_frame_count(meta, row_idx)
    tinted = recolor_faction(sheet, team_rgb)
    scale = float(render_height) / float(max(1, ch))
    rw = max(1, int(round(cw * scale)))
    rh = max(1, int(round(ch * scale)))

    canvas_w = max(240, rw * 2 + 80)
    canvas_h = rh + 54
    ground_y = canvas_h - 18 - int(round(meta.get("bottom_pad_ratio", 0.0) * rh))
    dur_ms = max(20, int(round(1000.0 / max(1.0, fps))))
    step_scroll = scroll_px_per_sec / max(1.0, fps)
    font = ImageFont.load_default()
    frames: list[Image.Image] = []

    total_frames = max(1, n * max(1, cycles))
    for i in range(total_frames):
        c = i % n
        bg = Image.new("RGBA", (canvas_w, canvas_h), (14, 22, 33, 255))
        draw = ImageDraw.Draw(bg)
        offset = int(round((i * step_scroll) % 24.0))
        draw.rectangle([0, ground_y, canvas_w, canvas_h], fill=(22, 30, 42, 255))
        draw.line([0, ground_y, canvas_w, ground_y], fill=(*team_rgb, 150), width=1)
        for gx in range(-24 - offset, canvas_w + 24, 24):
            draw.line([gx, ground_y + 1, gx - 6, canvas_h], fill=(42, 62, 82, 255), width=1)
        cell = tinted.crop((c * cw, row_idx * ch, (c + 1) * cw, (row_idx + 1) * ch)).resize(
            (rw, rh), Image.Resampling.LANCZOS
        )
        bg.alpha_composite(cell, ((canvas_w - rw) // 2, canvas_h - 18 - rh))
        draw.text((8, 6), f"WALK {c + 1}/{n} @ {fps:.1f}fps", fill=(210, 235, 250, 255), font=font)
        frames.append(bg.convert("RGB"))

    out_gif.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out_gif, save_all=True, append_images=frames[1:], duration=dur_ms, loop=0)


def build_sheets_overview(
    entries: list[Tuple[str, Image.Image, dict]],
    out_path: Path,
    faction_a: Tuple[int, int, int] = (57, 220, 235),
    faction_b: Tuple[int, int, int] = (255, 74, 101),
    row_labels: Iterable[str] = ("IDLE", "WALK", "ATTACK", "DEATH"),
) -> None:
    thumb_h = 84
    margin = 24
    labels = list(row_labels)
    font = ImageFont.load_default()

    section_heights = []
    max_w = 1200
    for _, _, meta in entries:
        cw, ch = meta["cell_width"], meta["cell_height"]
        tw = max(1, int(round(cw * (thumb_h / float(max(1, ch))))))
        cols = meta["cols"]
        rows = meta["rows"]
        max_w = max(max_w, 90 + (tw * cols + 24) * 2 + margin * 2)
        section_heights.append(48 + rows * (thumb_h + 12) + 20)

    total_h = margin * 2 + sum(section_heights)
    canvas = Image.new("RGBA", (max_w, total_h), (12, 18, 28, 255))
    draw = ImageDraw.Draw(canvas)

    y_cursor = margin
    for (unit_id, sheet, meta), sec_h in zip(entries, section_heights):
        draw.rectangle(
            [margin, y_cursor, max_w - margin, y_cursor + sec_h - 10],
            fill=(16, 24, 36, 255),
            outline=(45, 70, 92, 255),
            width=2,
        )
        rf_note = f", row_frames={meta['row_frames']}" if "row_frames" in meta else ""
        draw.text(
            (margin + 14, y_cursor + 10),
            f"{unit_id.upper()} {meta['cols']}x{meta['rows']} SPRITE SHEET "
            f"({sheet.size[0]}x{sheet.size[1]}, cell {meta['cell_width']}x{meta['cell_height']}{rf_note})",
            fill=(220, 242, 255, 255),
            font=font,
        )

        cw, ch = meta["cell_width"], meta["cell_height"]
        tw = max(1, int(round(cw * (thumb_h / float(max(1, ch))))))
        pad_b_px = meta.get("bottom_pad_ratio", 0.0) * thumb_h
        f_sheet = recolor_faction(sheet, faction_a)
        e_sheet = recolor_faction(sheet, faction_b)

        y_rows = y_cursor + 38
        for r in range(meta["rows"]):
            row_cols = row_frame_count(meta, r)
            ry = y_rows + r * (thumb_h + 12)
            road_y = int(round(ry + thumb_h - pad_b_px))
            label = labels[r] if r < len(labels) else f"ROW{r}"
            draw.text((margin + 14, ry + thumb_h // 2 - 6), label, fill=(160, 190, 210, 255), font=font)
            x_f = margin + 84
            x_e = x_f + tw * meta["cols"] + 36
            draw.line([x_f, road_y, x_f + tw * row_cols, road_y], fill=(*faction_a, 130), width=1)
            draw.line([x_e, road_y, x_e + tw * row_cols, road_y], fill=(*faction_b, 130), width=1)
            for c in range(row_cols):
                fc = f_sheet.crop((c * cw, r * ch, (c + 1) * cw, (r + 1) * ch)).resize(
                    (tw, thumb_h), Image.Resampling.LANCZOS
                )
                ec = (
                    e_sheet.crop((c * cw, r * ch, (c + 1) * cw, (r + 1) * ch))
                    .resize((tw, thumb_h), Image.Resampling.LANCZOS)
                    .transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                )
                canvas.alpha_composite(fc, (x_f + c * tw, ry))
                canvas.alpha_composite(ec, (x_e + c * tw, ry))
        y_cursor += sec_h

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def build_sprites_overview(
    items: list[Tuple[str, Image.Image]],
    out_path: Path,
    faction_a: Tuple[int, int, int] = (57, 220, 235),
    faction_b: Tuple[int, int, int] = (255, 74, 101),
) -> None:
    """Render static sprites side by side in both faction tints with road baseline lines."""
    thumb_h = 156
    margin = 24
    col_widths = []
    for _, im in items:
        tw = max(90, int(round(im.size[0] * (thumb_h / float(max(1, im.size[1]))))))
        col_widths.append(tw + 40)

    total_w = max(720, margin * 2 + sum(col_widths))
    total_h = 460
    canvas = Image.new("RGBA", (total_w, total_h), (12, 18, 28, 255))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    draw.rectangle([margin, 24, total_w - margin, 226], fill=(16, 26, 38, 255), outline=(45, 70, 92, 255), width=2)
    draw.line([margin, 206, total_w - margin, 206], fill=(*faction_a, 140), width=2)
    draw.text((margin + 12, 32), f"FACTION A {faction_a} (FACING RIGHT)", fill=(220, 242, 255, 255), font=font)

    draw.rectangle([margin, 242, total_w - margin, 444], fill=(22, 20, 32, 255), outline=(92, 48, 60, 255), width=2)
    draw.line([margin, 424, total_w - margin, 424], fill=(*faction_b, 140), width=2)
    draw.text((margin + 12, 250), f"FACTION B {faction_b} (FACING LEFT)", fill=(255, 205, 215, 255), font=font)

    x_cursor = margin + 20
    for (asset_id, im), cw in zip(items, col_widths):
        tw = max(1, int(round(im.size[0] * (thumb_h / float(max(1, im.size[1]))))))
        fa = recolor_faction(im, faction_a).resize((tw, thumb_h), Image.Resampling.LANCZOS)
        fb = (
            recolor_faction(im, faction_b)
            .resize((tw, thumb_h), Image.Resampling.LANCZOS)
            .transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        )
        px = x_cursor + (cw - tw) // 2
        canvas.alpha_composite(fa, (px, 206 - thumb_h))
        canvas.alpha_composite(fb, (px, 424 - thumb_h))
        draw.text((x_cursor + 8, 210), f"{asset_id} ({im.size[0]}x{im.size[1]})", fill=(185, 210, 225, 255), font=font)
        x_cursor += cw

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def _parse_triples(specs: list[str]) -> list[Tuple[str, Image.Image, dict]]:
    out = []
    for spec in specs:
        asset_id, png_str, meta_str = spec.split(":", 2)
        im = Image.open(png_str).convert("RGBA")
        meta = json.loads(Path(meta_str).read_text(encoding="utf-8"))
        out.append((asset_id, im, meta))
    return out


def _parse_pairs(specs: list[str]) -> list[Tuple[str, Image.Image]]:
    out = []
    for spec in specs:
        asset_id, png_str = spec.split(":", 1)
        out.append((asset_id, Image.open(png_str).convert("RGBA")))
    return out


def shave_alpha_frontier(
    rgba: Image.Image,
    passes: int = 1,
    *,
    bg_alpha: int = 10,
    shave_step: int = 24,
) -> Image.Image:
    """Shave only the outermost frontier pixels adjacent to background per pass without blurring interiors."""
    if passes <= 0:
        return rgba
    out = rgba.copy()
    w, h = out.size
    px = out.load()
    for _ in range(passes):
        frontier: list[Tuple[int, int]] = []
        for y in range(h):
            for x in range(w):
                a = px[x, y][3]
                if a <= bg_alpha:
                    continue
                if (
                    x == 0
                    or x == w - 1
                    or y == 0
                    or y == h - 1
                    or px[x - 1, y][3] <= bg_alpha
                    or px[x + 1, y][3] <= bg_alpha
                    or px[x, y - 1][3] <= bg_alpha
                    or px[x, y + 1][3] <= bg_alpha
                ):
                    frontier.append((x, y))
        if not frontier:
            break
        for x, y in frontier:
            r, g, b, a = px[x, y]
            na = max(0, a - shave_step)
            px[x, y] = (0, 0, 0, 0) if na == 0 else (r, g, b, na)
    return out


def double_background_matte(
    black_img: Image.Image,
    white_img: Image.Image,
    *,
    tolerance: float = 50.0,
    edge_contrast: float = 50.0,
    frontier_erode_passes: int = 0,
    bleed_px: int = 2,
) -> Image.Image:
    """Recover exact semi-transparent RGBA from identical pure-black and pure-white background renders."""
    if black_img.size != white_img.size:
        raise ValueError(f"Dimension mismatch: black={black_img.size} vs white={white_img.size}")
    w, h = black_img.size
    b_px = black_img.convert("RGB").load()
    w_px = white_img.convert("RGB").load()
    rgba = Image.new("RGBA", (w, h))
    dst = rgba.load()

    tol_scale = 0.5 + float(tolerance) / 100.0
    gamma = 0.5 + float(edge_contrast) / 100.0

    for y in range(h):
        for x in range(w):
            rb, gb, bb = b_px[x, y]
            rw, gw, bw = w_px[x, y]
            diff = ((rw - rb) + (gw - gb) + (bw - bb)) / 3.0
            alpha_f = max(0.0, min(255.0, 255.0 - diff * tol_scale))
            alpha = int(round(255.0 * ((alpha_f / 255.0) ** gamma))) if alpha_f > 0.0 else 0
            if alpha <= 0:
                dst[x, y] = (0, 0, 0, 0)
            else:
                r = min(255, max(0, int(round(rb * 255.0 / alpha))))
                g = min(255, max(0, int(round(gb * 255.0 / alpha))))
                b = min(255, max(0, int(round(bb * 255.0 / alpha))))
                dst[x, y] = (r, g, b, alpha)

    if frontier_erode_passes > 0:
        rgba = shave_alpha_frontier(rgba, passes=frontier_erode_passes)
    if bleed_px > 0:
        rgba = alpha_bleed(rgba, iterations=bleed_px)
    return rgba


def process_double_bg_matte(
    black_path: Path,
    white_path: Path,
    out_path: Path,
    *,
    tolerance: float = 50.0,
    edge_contrast: float = 50.0,
    frontier_erode_passes: int = 0,
    bleed_px: int = 2,
    crop_tight: bool = False,
    pad: int = 0,
) -> Image.Image:
    black_im = Image.open(black_path)
    white_im = Image.open(white_path)
    rgba = double_background_matte(
        black_im,
        white_im,
        tolerance=tolerance,
        edge_contrast=edge_contrast,
        frontier_erode_passes=frontier_erode_passes,
        bleed_px=0 if crop_tight else bleed_px,
    )
    if crop_tight:
        bbox = tight_alpha_bbox(rgba, alpha_cutoff=8)
        if bbox is None:
            raise RuntimeError(f"No opaque foreground pixels recovered from {black_path} / {white_path}")
        cropped = rgba.crop(bbox)
        if pad > 0:
            canvas = Image.new("RGBA", (cropped.size[0] + pad * 2, cropped.size[1] + pad * 2), (0, 0, 0, 0))
            canvas.paste(cropped, (pad, pad))
            rgba = canvas
        else:
            rgba = cropped
        if bleed_px > 0:
            rgba = alpha_bleed(rgba, iterations=bleed_px)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    rgba.save(out_path)
    return rgba


def extract_video_frames(
    video_path: Path,
    out_dir: Path,
    *,
    fps: float = 12.0,
    start_sec: float = 0.0,
    duration_sec: float | None = None,
    max_frames: int = 64,
    contact_sheet_out: Path | None = None,
    thumb_size: int = 128,
) -> dict:
    """Extract sequential PNG frames from a video via local ffmpeg and render a numbered contact sheet."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg was not found on PATH; install ffmpeg to use extract-video.")
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("frame_*.png"):
        stale.unlink()

    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
    if start_sec > 0:
        cmd.extend(["-ss", str(start_sec)])
    cmd.extend(["-i", str(video_path)])
    if duration_sec is not None and duration_sec > 0:
        cmd.extend(["-t", str(duration_sec)])
    cmd.extend(["-vf", f"fps={fps}", "-frames:v", str(max(1, max_frames)), str(out_dir / "frame_%04d.png")])
    subprocess.run(cmd, check=True, capture_output=True, text=True)

    frames = sorted(out_dir.glob("frame_*.png"))
    if not frames:
        raise RuntimeError(f"No frames extracted from {video_path}")

    cs_path = contact_sheet_out if contact_sheet_out is not None else (out_dir / "contact_sheet.png")
    cols = min(8, max(1, len(frames)))
    rows = int(math.ceil(len(frames) / float(cols)))
    tile_w = thumb_size + 12
    tile_h = thumb_size + 24
    sheet = Image.new("RGBA", (cols * tile_w + 16, rows * tile_h + 16), (18, 22, 30, 255))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    for idx, fpath in enumerate(frames):
        r, c = idx // cols, idx % cols
        x0 = 8 + c * tile_w
        y0 = 8 + r * tile_h
        draw.rectangle([x0, y0, x0 + tile_w - 4, y0 + tile_h - 4], fill=(24, 30, 40, 255), outline=(54, 66, 84, 255))
        im = Image.open(fpath).convert("RGBA")
        scale = min(float(thumb_size - 8) / max(1, im.size[0]), float(thumb_size - 8) / max(1, im.size[1]))
        tw = max(1, int(round(im.size[0] * scale)))
        th = max(1, int(round(im.size[1] * scale)))
        thumb = im.resize((tw, th), Image.Resampling.LANCZOS)
        sheet.alpha_composite(thumb, (x0 + (tile_w - 4 - tw) // 2, y0 + 18 + (thumb_size - th) // 2))
        draw.text((x0 + 6, y0 + 4), f"#{idx}", fill=(220, 240, 255, 255), font=font)

    cs_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(cs_path)
    return {
        "frames_dir": str(out_dir),
        "frame_count": len(frames),
        "frames": [str(p) for p in frames],
        "contact_sheet": str(cs_path),
    }


def _snap_pixels_with_cli(
    rgba: Image.Image,
    *,
    snapper_bin: str,
    colors: int,
    pixel_size: int | None = None,
) -> Image.Image:
    with tempfile.TemporaryDirectory() as tmp:
        in_p = Path(tmp) / "in.png"
        out_p = Path(tmp) / "out.png"
        rgba.save(in_p)
        cmd = [snapper_bin, str(in_p), str(out_p), str(colors)]
        if pixel_size is not None and pixel_size > 0:
            cmd.extend(["--pixel-size", str(pixel_size)])
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        return Image.open(out_p).convert("RGBA")


def pack_frame_files(
    frame_paths: list[Path],
    out_png: Path,
    out_meta: Path | None = None,
    *,
    target_standing_height: int = 128,
    anchor_mode: str = "foot",
    chroma_key: str = "none",
    key_low: float = 34.0,
    key_high: float = 96.0,
    pixel_snap_colors: int | None = None,
    pixel_snap_size: int | None = None,
    bleed_px: int = 2,
    row_name: str = "action",
    cols_per_row: int | None = None,
    pad_x: int = 8,
    pad_top: int = 8,
    pad_bottom: int = 6,
) -> Tuple[Image.Image, dict]:
    """Pack selected frame PNGs into an aligned sprite sheet with optional chroma-key and pixel snapping."""
    if not frame_paths:
        raise ValueError("No frame files supplied to pack_frame_files.")
    snapper_bin: str | None = None
    if pixel_snap_colors is not None:
        snapper_bin = shutil.which("spritefusion-pixel-snapper")
        if not snapper_bin:
            raise RuntimeError("spritefusion-pixel-snapper not found on PATH.")

    cropped: list[Image.Image] = []
    for fpath in frame_paths:
        im = Image.open(fpath)
        if chroma_key in ("green", "magenta"):
            rgba = chroma_key_and_despill(
                im.convert("RGB"),
                key_threshold_low=key_low,
                key_threshold_high=key_high,
                key_color=chroma_key,
            )
            rgba = remove_isolated_corner_watermark(rgba)
            rgba = strip_border_specks(rgba)
        else:
            rgba = im.convert("RGBA")
        if snapper_bin is not None and pixel_snap_colors is not None:
            rgba = _snap_pixels_with_cli(
                rgba,
                snapper_bin=snapper_bin,
                colors=pixel_snap_colors,
                pixel_size=pixel_snap_size,
            )
        bbox = tight_alpha_bbox(rgba, alpha_cutoff=18)
        if bbox is None:
            raise RuntimeError(f"Frame has no opaque foreground pixels: {fpath}")
        cropped.append(rgba.crop(bbox))

    heights = sorted(im.size[1] for im in cropped)
    h_ref = heights[len(heights) // 2]
    scale = float(target_standing_height) / float(max(1, h_ref))

    per_row = cols_per_row if (cols_per_row is not None and cols_per_row > 0) else len(cropped)
    rows_raw = [cropped[i : i + per_row] for i in range(0, len(cropped), per_row)]
    rows_count = len(rows_raw)

    scaled_rows: list[list[Tuple[Image.Image, float]]] = []
    for r, row_imgs in enumerate(rows_raw):
        row_scaled: list[Tuple[Image.Image, float]] = []
        for im in row_imgs:
            nw = max(1, int(round(im.size[0] * scale)))
            nh = max(1, int(round(im.size[1] * scale)))
            res = im.resize((nw, nh), Image.Resampling.LANCZOS)
            ax = anchor_x_of_frame(res, r, rows_count, anchor_mode)
            row_scaled.append((res, ax))
        scaled_rows.append(row_scaled)

    sheet, meta = _pack_sheet_rows(
        scaled_rows,
        out_png=out_png,
        out_meta=out_meta,
        target_standing_height=target_standing_height,
        anchor_mode=anchor_mode,
        pad_x=pad_x,
        pad_top=pad_top,
        pad_bottom=pad_bottom,
        bleed_px=bleed_px,
    )
    if rows_count == 1:
        meta["animations"] = {row_name: 0}
        if out_meta is not None:
            out_meta.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return sheet, meta


def mirror_spritesheet_row(
    sheet_path: Path,
    meta_path: Path,
    out_png: Path,
    out_meta: Path | None = None,
    *,
    source_row: int,
    target_row: int | None = None,
    target_name: str | None = None,
    flip_mode: str = "horizontal",
    bleed_px: int = 2,
) -> Tuple[Image.Image, dict]:
    """Mirror a sprite-sheet row horizontally or vertically while preserving the horizontal anchor pivot."""
    sheet = Image.open(sheet_path).convert("RGBA")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    cols = int(meta["cols"])
    rows = int(meta["rows"])
    cw = int(meta["cell_width"])
    ch = int(meta["cell_height"])
    if not (0 <= source_row < rows):
        raise ValueError(f"source_row={source_row} out of bounds for rows={rows}")

    row_frames = [row_frame_count(meta, r) for r in range(rows)]
    src_count = row_frames[source_row]
    anchor_px = cw * float(meta.get("anchor_x_ratio", 0.5))

    mirrored_cells: list[Image.Image] = []
    for c in range(src_count):
        cell = sheet.crop((c * cw, source_row * ch, (c + 1) * cw, (source_row + 1) * ch))
        if flip_mode == "vertical":
            mirrored_cells.append(cell.transpose(Image.Transpose.FLIP_TOP_BOTTOM))
        else:
            flipped = cell.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            dx = int(round(2.0 * anchor_px - (cw - 1)))
            if dx == 0:
                mirrored_cells.append(flipped)
            else:
                aligned = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
                aligned.paste(flipped, (dx, 0))
                mirrored_cells.append(aligned)

    if target_row is None:
        dest_row = rows
        new_rows = rows + 1
        new_rf = [*row_frames, src_count]
    else:
        if not (0 <= target_row < rows):
            raise ValueError(f"target_row={target_row} out of bounds for rows={rows}")
        dest_row = target_row
        new_rows = rows
        new_rf = list(row_frames)
        new_rf[dest_row] = src_count

    out_sheet = Image.new("RGBA", (cols * cw, new_rows * ch), (0, 0, 0, 0))
    for r in range(rows):
        if r == dest_row:
            continue
        row_strip = sheet.crop((0, r * ch, cols * cw, (r + 1) * ch))
        out_sheet.paste(row_strip, (0, r * ch))
    for c, mcell in enumerate(mirrored_cells):
        out_sheet.paste(mcell, (c * cw, dest_row * ch))

    if bleed_px > 0:
        out_sheet = alpha_bleed(out_sheet, iterations=bleed_px)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    out_sheet.save(out_png)

    out_meta_dict = dict(meta)
    out_meta_dict["rows"] = new_rows
    out_meta_dict["cols"] = cols
    if any(count != cols for count in new_rf):
        out_meta_dict["row_frames"] = new_rf
    else:
        out_meta_dict.pop("row_frames", None)

    animations = dict(meta.get("animations") or {})
    if target_name:
        animations[target_name] = dest_row
    out_meta_dict["animations"] = animations

    if out_meta is not None:
        out_meta.parent.mkdir(parents=True, exist_ok=True)
        out_meta.write_text(json.dumps(out_meta_dict, indent=2) + "\n", encoding="utf-8")
    return out_sheet, out_meta_dict


def export_html_workbench(
    sheet_path: Path,
    meta_path: Path | None,
    out_html: Path,
    *,
    title: str = "2D Sprite Workbench",
    sandbox_mode: str = "topdown",
    fps: float = 9.0,
    row_labels: Iterable[str] | None = None,
    cols: int | None = None,
    rows: int | None = None,
) -> Path:
    """Export a standalone single-file offline HTML workbench with onion skin and WASD sandbox."""
    png_bytes = sheet_path.read_bytes()
    if meta_path is not None and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    else:
        im = Image.open(sheet_path)
        eff_cols = max(1, int(cols or 4))
        eff_rows = max(1, int(rows or 4))
        meta = {
            "cols": eff_cols,
            "rows": eff_rows,
            "cell_width": max(1, im.size[0] // eff_cols),
            "cell_height": max(1, im.size[1] // eff_rows),
            "anchor_x_ratio": 0.5,
            "bottom_pad_ratio": 0.0,
            "anchor_mode": "foot",
            "animations": {},
        }

    html_text = render_workbench_html(
        png_bytes,
        meta,
        title=title,
        sandbox_mode=sandbox_mode,
        fps=fps,
        row_labels=row_labels,
    )
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html_text, encoding="utf-8")
    return out_html


def run_recipe(
    recipe_path: Path,
    *,
    input_path: Path | None = None,
    output_dir: Path | None = None,
) -> dict:
    """Execute a declarative schema-1 JSON post-processing recipe sequentially."""
    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    steps = recipe.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValueError(f"Recipe {recipe_path} must declare a non-empty 'steps' array.")

    base_dir = recipe_path.parent.resolve()
    out_dir = (output_dir if output_dir is not None else base_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    current_png: Path | None = input_path.resolve() if input_path is not None else None
    current_meta: Path | None = None

    def resolve_in(raw_p: str | None, fallback: Path | None = None) -> Path:
        if raw_p:
            p = Path(raw_p)
            if p.is_absolute():
                return p
            cand_out = (out_dir / p).resolve()
            if cand_out.exists():
                return cand_out
            return (base_dir / p).resolve()
        if fallback is not None:
            return fallback
        raise ValueError("Missing input path for recipe step.")

    def resolve_out(raw_p: str | None, default_name: str) -> Path:
        p = Path(raw_p) if raw_p else Path(default_name)
        return p if p.is_absolute() else (out_dir / p).resolve()

    receipts: list[dict] = []
    for idx, step in enumerate(steps):
        if not isinstance(step, dict) or "op" not in step:
            raise ValueError(f"Step {idx} in {recipe_path} must be an object with 'op'.")
        op = str(step["op"])
        if op == "chroma_key":
            src = resolve_in(step.get("input"), current_png)
            dst = resolve_out(step.get("output"), f"step_{idx}_keyed.png")
            rgba = chroma_key_and_despill(
                Image.open(src).convert("RGB"),
                key_threshold_low=float(step.get("key_low", 28.0)),
                key_threshold_high=float(step.get("key_high", 95.0)),
                key_color=str(step.get("key_color", "green")),
            )
            rgba = remove_isolated_corner_watermark(rgba)
            rgba = alpha_bleed(rgba, iterations=int(step.get("bleed_px", 2)))
            dst.parent.mkdir(parents=True, exist_ok=True)
            rgba.save(dst)
            current_png = dst
            receipts.append({"step": idx, "op": op, "output": str(dst), "size": list(rgba.size)})
        elif op == "double_bg_matte":
            black_p = resolve_in(step.get("black"))
            white_p = resolve_in(step.get("white"))
            dst = resolve_out(step.get("output"), f"step_{idx}_matted.png")
            im = process_double_bg_matte(
                black_p,
                white_p,
                dst,
                tolerance=float(step.get("tolerance", 50.0)),
                edge_contrast=float(step.get("edge_contrast", 50.0)),
                frontier_erode_passes=int(step.get("erode_passes", 0)),
                bleed_px=int(step.get("bleed_px", 2)),
                crop_tight=bool(step.get("crop_tight", False)),
                pad=int(step.get("pad", 0)),
            )
            current_png = dst
            receipts.append({"step": idx, "op": op, "output": str(dst), "size": list(im.size)})
        elif op == "spritesheet":
            src = resolve_in(step.get("input"), current_png)
            dst = resolve_out(step.get("output"), f"step_{idx}_sheet.png")
            dst_meta = resolve_out(step.get("meta"), str(dst.with_suffix(".sheet.json")))
            sheet, meta = process_spritesheet(
                src,
                dst,
                dst_meta,
                target_standing_height=int(step.get("target_height", 144)),
                cols=int(step.get("cols", 4)),
                rows=int(step.get("rows", 4)),
                anchor_mode=str(step.get("anchor_mode", "foot")),
                key_low=float(step.get("key_low", 34.0)),
                key_high=float(step.get("key_high", 96.0)),
                key_color=str(step.get("key_color", "green")),
                bleed_px=int(step.get("bleed_px", 2)),
            )
            current_png, current_meta = dst, dst_meta
            receipts.append({"step": idx, "op": op, "output": str(dst), "meta": str(dst_meta), "size": list(sheet.size)})
        elif op == "splice_row":
            base_p = resolve_in(step.get("base_sheet"), current_png)
            base_m = resolve_in(step.get("base_meta"), current_meta or base_p.with_suffix(".sheet.json"))
            strip_p = resolve_in(step.get("strip"))
            dst = resolve_out(step.get("output"), f"step_{idx}_spliced.png")
            dst_meta = resolve_out(step.get("meta"), str(dst.with_suffix(".sheet.json")))
            sheet, _ = splice_spritesheet_row(
                base_p,
                base_m,
                strip_p,
                dst,
                dst_meta,
                row_index=int(step.get("row_index", 1)),
                strip_cols=int(step.get("strip_cols", 4)),
                strip_rows=int(step.get("strip_rows", 2)),
                strip_scale_ref=str(step.get("strip_scale_ref", "auto")),
                key_color=str(step.get("key_color", "green")),
                bleed_px=int(step.get("bleed_px", 2)),
            )
            current_png, current_meta = dst, dst_meta
            receipts.append({"step": idx, "op": op, "output": str(dst), "meta": str(dst_meta), "size": list(sheet.size)})
        elif op == "mirror_row":
            src = resolve_in(step.get("sheet"), current_png)
            src_m = resolve_in(step.get("meta"), current_meta or src.with_suffix(".sheet.json"))
            dst = resolve_out(step.get("output"), f"step_{idx}_mirrored.png")
            dst_meta = resolve_out(step.get("out_meta"), str(dst.with_suffix(".sheet.json")))
            sheet, meta = mirror_spritesheet_row(
                src,
                src_m,
                dst,
                dst_meta,
                source_row=int(step["source_row"]),
                target_row=step.get("target_row"),
                target_name=step.get("target_name"),
                flip_mode=str(step.get("flip_mode", "horizontal")),
                bleed_px=int(step.get("bleed_px", 2)),
            )
            current_png, current_meta = dst, dst_meta
            receipts.append({"step": idx, "op": op, "output": str(dst), "meta": str(dst_meta), "rows": meta["rows"]})
        elif op == "audit_walk":
            src = resolve_in(step.get("sheet"), current_png)
            src_m = resolve_in(step.get("meta"), current_meta or src.with_suffix(".sheet.json"))
            res = measure_walk_gait(
                Image.open(src).convert("RGBA"),
                json.loads(src_m.read_text(encoding="utf-8")),
                row_idx=int(step.get("row_index", 1)),
            )
            receipts.append({"step": idx, "op": op, "passed": res["passed"], "failures": res["failures"]})
            if step.get("strict", False) and not res["passed"]:
                raise RuntimeError(f"Recipe audit_walk failed: {res['failures']}")
        elif op == "export_workbench":
            src = resolve_in(step.get("sheet"), current_png)
            src_m = resolve_in(step.get("meta"), current_meta or src.with_suffix(".sheet.json"))
            dst_html = resolve_out(step.get("output"), f"step_{idx}_workbench.html")
            export_html_workbench(
                src,
                src_m if src_m.is_file() else None,
                dst_html,
                title=str(step.get("title", "2D Sprite Workbench")),
                sandbox_mode=str(step.get("sandbox_mode", step.get("preset", "topdown"))),
                fps=float(step.get("fps", 9.0)),
                row_labels=step.get("row_labels"),
            )
            receipts.append({"step": idx, "op": op, "output": str(dst_html)})
        else:
            raise ValueError(f"Unsupported recipe step op: {op!r}")

    return {
        "recipe": str(recipe_path),
        "steps": receipts,
        "final_png": str(current_png) if current_png is not None else None,
        "final_meta": str(current_meta) if current_meta is not None else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Post-process green-screen 2D game art assets.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sprite = sub.add_parser("sprite", help="Process a single static chroma-keyed sprite.")
    p_sprite.add_argument("--input", type=Path, required=True)
    p_sprite.add_argument("--output", type=Path, required=True)
    p_sprite.add_argument("--target-height", type=int, required=True)
    p_sprite.add_argument("--pad", type=int, default=4)
    p_sprite.add_argument("--key-low", type=float, default=28.0)
    p_sprite.add_argument("--key-high", type=float, default=95.0)
    p_sprite.add_argument("--key-color", choices=("green", "magenta"), default="green")
    p_sprite.add_argument("--bleed-px", type=int, default=2)

    p_ui = sub.add_parser("nine-slice", help="Process and optionally symmetrize a 9-slice UI frame.")
    p_ui.add_argument("--input", type=Path, required=True)
    p_ui.add_argument("--output", type=Path, required=True)
    p_ui.add_argument("--size", type=int, default=68)
    p_ui.add_argument("--no-symmetrize", action="store_true")
    p_ui.add_argument("--key-low", type=float, default=28.0)
    p_ui.add_argument("--key-high", type=float, default=95.0)
    p_ui.add_argument("--key-color", choices=("green", "magenta"), default="green")
    p_ui.add_argument("--bleed-px", type=int, default=2)

    p_sheet = sub.add_parser("spritesheet", help="Slice and align a chroma-keyed animated sprite sheet.")
    p_sheet.add_argument("--input", type=Path, required=True)
    p_sheet.add_argument("--output", type=Path, required=True)
    p_sheet.add_argument("--meta", type=Path, default=None)
    p_sheet.add_argument("--target-height", type=int, required=True)
    p_sheet.add_argument("--cols", type=int, default=4)
    p_sheet.add_argument("--rows", type=int, default=4)
    p_sheet.add_argument("--anchor-mode", choices=("foot", "center"), default="foot")
    p_sheet.add_argument("--gif-out", type=Path, default=None)
    p_sheet.add_argument("--preview-rgb", default="57,220,235")
    p_sheet.add_argument("--row-labels", default="IDLE,WALK,ATTACK,DEATH")
    p_sheet.add_argument("--key-low", type=float, default=34.0)
    p_sheet.add_argument("--key-high", type=float, default=96.0)
    p_sheet.add_argument("--key-color", choices=("green", "magenta"), default="green")
    p_sheet.add_argument("--bleed-px", type=int, default=2)
    p_sheet.add_argument("--audit-walk-gait", action="store_true")

    p_splice = sub.add_parser("splice-row", help="Replace one row of an existing sprite sheet from a single-action strip.")
    p_splice.add_argument("--base-sheet", type=Path, required=True)
    p_splice.add_argument("--base-meta", type=Path, default=None)
    p_splice.add_argument("--strip", type=Path, required=True)
    p_splice.add_argument("--output", type=Path, required=True)
    p_splice.add_argument("--meta", type=Path, default=None)
    p_splice.add_argument("--row-index", type=int, default=1)
    p_splice.add_argument("--strip-cols", type=int, default=4)
    p_splice.add_argument("--strip-rows", type=int, default=2)
    p_splice.add_argument("--target-height", type=int, default=None)
    p_splice.add_argument("--anchor-mode", choices=("foot", "center"), default=None)
    p_splice.add_argument("--strip-scale-ref", choices=("auto", "bbox", "body"), default="auto")
    p_splice.add_argument("--strip-height-mult", type=float, default=1.0)
    p_splice.add_argument("--gif-out", type=Path, default=None)
    p_splice.add_argument("--preview-rgb", default="57,220,235")
    p_splice.add_argument("--row-labels", default="IDLE,WALK,ATTACK,DEATH")
    p_splice.add_argument("--key-low", type=float, default=34.0)
    p_splice.add_argument("--key-high", type=float, default=96.0)
    p_splice.add_argument("--key-color", choices=("green", "magenta"), default="green")
    p_splice.add_argument("--bleed-px", type=int, default=2)
    p_splice.add_argument("--audit-walk-gait", action="store_true")

    p_audit = sub.add_parser("audit-walk", help="Run quantitative bipedal anti-slide gait checks on a sprite sheet row.")
    p_audit.add_argument("--sheet", type=Path, required=True)
    p_audit.add_argument("--meta", type=Path, default=None)
    p_audit.add_argument("--row-index", type=int, default=1)
    p_audit.add_argument("--max-torso-jitter", type=float, default=3.0)
    p_audit.add_argument("--min-span-range", type=int, default=25)
    p_audit.add_argument("--min-adj-diff", type=float, default=0.40)
    p_audit.add_argument("--max-head-bob", type=float, default=10.0)
    p_audit.add_argument("--max-leg-lum-flips", type=int, default=2)

    p_scroll = sub.add_parser(
        "preview-walk-scroll", help="Export a scrolling-ground walk preview GIF at realistic FPS and scale."
    )
    p_scroll.add_argument("--sheet", type=Path, required=True)
    p_scroll.add_argument("--meta", type=Path, default=None)
    p_scroll.add_argument("--output", type=Path, required=True)
    p_scroll.add_argument("--row-index", type=int, default=1)
    p_scroll.add_argument("--fps", type=float, default=9.0)
    p_scroll.add_argument("--render-height", type=int, default=84)
    p_scroll.add_argument("--scroll-px-per-sec", type=float, default=95.0)
    p_scroll.add_argument("--preview-rgb", default="57,220,235")

    p_s_ov = sub.add_parser("sheets-overview", help="Render dual-faction overview for processed sprite sheets.")
    p_s_ov.add_argument("--items", nargs="+", required=True, help="id:sheet.png:sheet.json entries")
    p_s_ov.add_argument("--output", type=Path, required=True)
    p_s_ov.add_argument("--faction-a", default="57,220,235")
    p_s_ov.add_argument("--faction-b", default="255,74,101")
    p_s_ov.add_argument("--row-labels", default="IDLE,WALK,ATTACK,DEATH")

    p_st_ov = sub.add_parser("sprites-overview", help="Render dual-faction overview for processed static sprites.")
    p_st_ov.add_argument("--items", nargs="+", required=True, help="id:sprite.png entries")
    p_st_ov.add_argument("--output", type=Path, required=True)
    p_st_ov.add_argument("--faction-a", default="57,220,235")
    p_st_ov.add_argument("--faction-b", default="255,74,101")

    p_dbm = sub.add_parser(
        "double-bg-matte",
        help="Recover exact semi-transparent RGBA from pure-black and pure-white background renders.",
    )
    p_dbm.add_argument("--black", type=Path, required=True)
    p_dbm.add_argument("--white", type=Path, required=True)
    p_dbm.add_argument("--output", type=Path, required=True)
    p_dbm.add_argument("--tolerance", type=float, default=50.0)
    p_dbm.add_argument("--edge-contrast", type=float, default=50.0)
    p_dbm.add_argument("--erode-passes", type=int, default=0)
    p_dbm.add_argument("--bleed-px", type=int, default=2)
    p_dbm.add_argument("--crop-tight", action="store_true")
    p_dbm.add_argument("--pad", type=int, default=0)

    p_ev = sub.add_parser("extract-video", help="Extract sequential PNG frames and a numbered contact sheet via ffmpeg.")
    p_ev.add_argument("--input", type=Path, required=True)
    p_ev.add_argument("--out-dir", type=Path, required=True)
    p_ev.add_argument("--fps", type=float, default=12.0)
    p_ev.add_argument("--start", type=float, default=0.0)
    p_ev.add_argument("--duration", type=float, default=None)
    p_ev.add_argument("--max-frames", type=int, default=64)
    p_ev.add_argument("--contact-sheet", type=Path, default=None)
    p_ev.add_argument("--thumb-size", type=int, default=128)

    p_pf = sub.add_parser("pack-frames", help="Pack selected frame PNGs into an aligned sprite sheet.")
    p_pf.add_argument("--frames-dir", type=Path, default=None)
    p_pf.add_argument("--indices", default=None, help="Comma-separated 0-based frame indices inside --frames-dir")
    p_pf.add_argument("--frames", nargs="+", type=Path, default=None)
    p_pf.add_argument("--output", type=Path, required=True)
    p_pf.add_argument("--meta", type=Path, default=None)
    p_pf.add_argument("--target-height", type=int, default=128)
    p_pf.add_argument("--anchor-mode", choices=("foot", "center"), default="foot")
    p_pf.add_argument("--chroma-key", choices=("none", "green", "magenta"), default="none")
    p_pf.add_argument("--key-low", type=float, default=34.0)
    p_pf.add_argument("--key-high", type=float, default=96.0)
    p_pf.add_argument("--pixel-snap-colors", type=int, default=None)
    p_pf.add_argument("--pixel-snap-size", type=int, default=None)
    p_pf.add_argument("--row-name", default="action")
    p_pf.add_argument("--cols-per-row", type=int, default=None)
    p_pf.add_argument("--bleed-px", type=int, default=2)
    p_pf.add_argument("--gif-out", type=Path, default=None)
    p_pf.add_argument("--preview-rgb", default="57,220,235")

    p_mr = sub.add_parser("mirror-row", help="Mirror one sprite-sheet row horizontally or vertically around its anchor.")
    p_mr.add_argument("--sheet", type=Path, required=True)
    p_mr.add_argument("--meta", type=Path, default=None)
    p_mr.add_argument("--output", type=Path, required=True)
    p_mr.add_argument("--out-meta", type=Path, default=None)
    p_mr.add_argument("--source-row", type=int, required=True)
    p_mr.add_argument("--target-row", type=int, default=None)
    p_mr.add_argument("--target-name", default=None)
    p_mr.add_argument("--flip-mode", choices=("horizontal", "vertical"), default="horizontal")
    p_mr.add_argument("--bleed-px", type=int, default=2)

    p_rr = sub.add_parser("run-recipe", help="Run a declarative schema-1 JSON post-processing recipe.")
    p_rr.add_argument("--recipe", type=Path, required=True)
    p_rr.add_argument("--input", type=Path, default=None)
    p_rr.add_argument("--out-dir", type=Path, default=None)

    p_wb = sub.add_parser(
        "export-workbench",
        help="Generate a zero-dependency single-file offline HTML sprite workbench with WASD sandbox.",
    )
    p_wb.add_argument("--sheet", type=Path, required=True)
    p_wb.add_argument("--meta", type=Path, default=None)
    p_wb.add_argument("--output", type=Path, required=True)
    p_wb.add_argument("--title", default="2D Sprite Workbench")
    p_wb.add_argument("--sandbox-mode", choices=("topdown", "sidescroller"), default="topdown")
    p_wb.add_argument("--fps", type=float, default=9.0)
    p_wb.add_argument("--row-labels", default=None)
    p_wb.add_argument("--cols", type=int, default=None)
    p_wb.add_argument("--rows", type=int, default=None)

    args = parser.parse_args()
    if args.command == "sprite":
        im = process_sprite(
            args.input,
            args.output,
            args.target_height,
            args.pad,
            args.key_low,
            args.key_high,
            args.key_color,
            args.bleed_px,
        )
        print(json.dumps({"output": str(args.output), "size": list(im.size)}, indent=2))
    elif args.command == "nine-slice":
        im = process_ui_frame(
            args.input,
            args.output,
            args.size,
            not args.no_symmetrize,
            args.key_low,
            args.key_high,
            args.key_color,
            args.bleed_px,
        )
        print(json.dumps({"output": str(args.output), "size": list(im.size)}, indent=2))
    elif args.command in ("spritesheet", "splice-row"):
        meta_path = args.meta if args.meta is not None else args.output.with_suffix(".sheet.json")
        if args.command == "spritesheet":
            sheet, meta = process_spritesheet(
                args.input,
                args.output,
                meta_path,
                args.target_height,
                args.cols,
                args.rows,
                args.anchor_mode,
                key_low=args.key_low,
                key_high=args.key_high,
                key_color=args.key_color,
                bleed_px=args.bleed_px,
            )
        else:
            base_meta_path = args.base_meta if args.base_meta is not None else args.base_sheet.with_suffix(".sheet.json")
            sheet, meta = splice_spritesheet_row(
                args.base_sheet,
                base_meta_path,
                args.strip,
                args.output,
                meta_path,
                row_index=args.row_index,
                strip_cols=args.strip_cols,
                strip_rows=args.strip_rows,
                target_standing_height=args.target_height,
                anchor_mode=args.anchor_mode,
                strip_scale_ref=args.strip_scale_ref,
                strip_height_mult=args.strip_height_mult,
                key_low=args.key_low,
                key_high=args.key_high,
                key_color=args.key_color,
                bleed_px=args.bleed_px,
            )
        if args.gif_out is not None:
            export_sheet_gif(
                sheet,
                meta,
                args.gif_out,
                parse_rgb(args.preview_rgb),
                [s.strip() for s in args.row_labels.split(",") if s.strip()],
            )
        payload: dict = {"output": str(args.output), "meta": str(meta_path), "sheet_size": list(sheet.size), **meta}
        gait_ok = True
        if args.audit_walk_gait:
            audit_res = measure_walk_gait(sheet, meta, row_idx=1)
            payload["walk_audit"] = audit_res
            gait_ok = bool(audit_res["passed"])
        print(json.dumps(payload, indent=2))
        if not gait_ok:
            sys.exit(2)
    elif args.command == "audit-walk":
        meta_path = args.meta if args.meta is not None else args.sheet.with_suffix(".sheet.json")
        sheet = Image.open(args.sheet).convert("RGBA")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        audit_res = measure_walk_gait(
            sheet,
            meta,
            row_idx=args.row_index,
            max_torso_jitter=args.max_torso_jitter,
            min_span_range=args.min_span_range,
            min_adj_diff=args.min_adj_diff,
            max_head_bob=args.max_head_bob,
            max_leg_lum_flips=args.max_leg_lum_flips,
        )
        print(json.dumps(audit_res, indent=2))
        if not audit_res["passed"]:
            sys.exit(2)
    elif args.command == "preview-walk-scroll":
        meta_path = args.meta if args.meta is not None else args.sheet.with_suffix(".sheet.json")
        sheet = Image.open(args.sheet).convert("RGBA")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        export_walk_scroll_gif(
            sheet,
            meta,
            args.output,
            row_idx=args.row_index,
            fps=args.fps,
            render_height=args.render_height,
            scroll_px_per_sec=args.scroll_px_per_sec,
            team_rgb=parse_rgb(args.preview_rgb),
        )
        print(json.dumps({"output": str(args.output)}, indent=2))
    elif args.command == "sheets-overview":
        build_sheets_overview(
            _parse_triples(args.items),
            args.output,
            parse_rgb(args.faction_a),
            parse_rgb(args.faction_b),
            [s.strip() for s in args.row_labels.split(",") if s.strip()],
        )
        print(json.dumps({"output": str(args.output)}, indent=2))
    elif args.command == "sprites-overview":
        build_sprites_overview(
            _parse_pairs(args.items),
            args.output,
            parse_rgb(args.faction_a),
            parse_rgb(args.faction_b),
        )
        print(json.dumps({"output": str(args.output)}, indent=2))
    elif args.command == "double-bg-matte":
        im = process_double_bg_matte(
            args.black,
            args.white,
            args.output,
            tolerance=args.tolerance,
            edge_contrast=args.edge_contrast,
            frontier_erode_passes=args.erode_passes,
            bleed_px=args.bleed_px,
            crop_tight=args.crop_tight,
            pad=args.pad,
        )
        print(json.dumps({"output": str(args.output), "size": list(im.size)}, indent=2))
    elif args.command == "extract-video":
        res = extract_video_frames(
            args.input,
            args.out_dir,
            fps=args.fps,
            start_sec=args.start,
            duration_sec=args.duration,
            max_frames=args.max_frames,
            contact_sheet_out=args.contact_sheet,
            thumb_size=args.thumb_size,
        )
        print(json.dumps(res, indent=2))
    elif args.command == "pack-frames":
        if args.frames:
            frame_paths = list(args.frames)
        elif args.frames_dir is not None:
            all_pngs = sorted(p for p in args.frames_dir.glob("*.png") if p.name != "contact_sheet.png")
            if args.indices:
                idxs = [int(tok.strip()) for tok in args.indices.split(",") if tok.strip()]
                frame_paths = [all_pngs[i] for i in idxs]
            else:
                frame_paths = all_pngs
        else:
            raise SystemExit("Supply either --frames-dir or --frames for pack-frames.")
        meta_path = args.meta if args.meta is not None else args.output.with_suffix(".sheet.json")
        sheet, meta = pack_frame_files(
            frame_paths,
            args.output,
            meta_path,
            target_standing_height=args.target_height,
            anchor_mode=args.anchor_mode,
            chroma_key=args.chroma_key,
            key_low=args.key_low,
            key_high=args.key_high,
            pixel_snap_colors=args.pixel_snap_colors,
            pixel_snap_size=args.pixel_snap_size,
            bleed_px=args.bleed_px,
            row_name=args.row_name,
            cols_per_row=args.cols_per_row,
        )
        if args.gif_out is not None:
            export_sheet_gif(sheet, meta, args.gif_out, parse_rgb(args.preview_rgb), [args.row_name.upper()])
        print(json.dumps({"output": str(args.output), "meta": str(meta_path), "sheet_size": list(sheet.size), **meta}, indent=2))
    elif args.command == "mirror-row":
        meta_path = args.meta if args.meta is not None else args.sheet.with_suffix(".sheet.json")
        out_meta = args.out_meta if args.out_meta is not None else args.output.with_suffix(".sheet.json")
        sheet, meta = mirror_spritesheet_row(
            args.sheet,
            meta_path,
            args.output,
            out_meta,
            source_row=args.source_row,
            target_row=args.target_row,
            target_name=args.target_name,
            flip_mode=args.flip_mode,
            bleed_px=args.bleed_px,
        )
        print(json.dumps({"output": str(args.output), "meta": str(out_meta), "sheet_size": list(sheet.size), **meta}, indent=2))
    elif args.command == "run-recipe":
        res = run_recipe(args.recipe, input_path=args.input, output_dir=args.out_dir)
        print(json.dumps(res, indent=2))
    elif args.command == "export-workbench":
        meta_path = args.meta if args.meta is not None else args.sheet.with_suffix(".sheet.json")
        labels = [s.strip() for s in args.row_labels.split(",") if s.strip()] if args.row_labels else None
        out_html = export_html_workbench(
            args.sheet,
            meta_path if meta_path.is_file() else None,
            args.output,
            title=args.title,
            sandbox_mode=args.sandbox_mode,
            fps=args.fps,
            row_labels=labels,
            cols=args.cols,
            rows=args.rows,
        )
        print(json.dumps({"output": str(out_html)}, indent=2))


if __name__ == "__main__":
    main()
