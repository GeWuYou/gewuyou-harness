#!/usr/bin/env python3
"""Product-neutral post-processor for green-screen 2D game art assets, 9-slice UI frames, and sprite sheets."""

from __future__ import annotations

import argparse
import colorsys
import json
import math
from pathlib import Path
from typing import Iterable, Tuple

from PIL import Image, ImageDraw, ImageFont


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


def measure_row_torso_jitter(sheet: Image.Image, meta: dict, row_idx: int = 1) -> float:
    """Return max horizontal torso-centroid drift (px) across frames of a sheet row."""
    cols = int(meta["cols"])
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
    raw = Image.open(raw_path).convert("RGB")
    rgba = chroma_key_and_despill(raw, key_threshold_low=key_low, key_threshold_high=key_high, key_color=key_color)
    rgba = remove_isolated_corner_watermark(rgba)
    w, h = rgba.size
    px = rgba.load()

    row_counts = [sum(1 for x in range(w) if px[x, y][3] > 28) for y in range(h)]
    y_splits = [0]
    for r in range(1, rows):
        y_splits.append(find_valley_split(row_counts, int(round(h * r / rows)), int(h * 0.08)))
    y_splits.append(h)

    upright_rows = max(1, min(2, rows - 1)) if rows > 1 else 1
    cropped_cells: list[list[Image.Image]] = []
    upright_heights: list[int] = []

    for r in range(rows):
        y0, y1 = y_splits[r], y_splits[r + 1]
        col_counts = [sum(1 for y in range(y0, y1) if px[x, y][3] > 28) for x in range(w)]
        x_splits = [0]
        for c in range(1, cols):
            x_splits.append(find_valley_split(col_counts, int(round(w * c / cols)), int(w * 0.07)))
        x_splits.append(w)

        row_imgs: list[Image.Image] = []
        for c in range(cols):
            cell = rgba.crop((x_splits[c], y0, x_splits[c + 1], y1))
            cell = strip_border_specks(cell)
            bbox = tight_alpha_bbox(cell, alpha_cutoff=24)
            if bbox is None:
                raise RuntimeError(f"Empty frame at row={r} col={c} in {raw_path}")
            cropped = cell.crop(bbox)
            row_imgs.append(cropped)
            if r < upright_rows:
                upright_heights.append(cropped.size[1])
        cropped_cells.append(row_imgs)

    upright_heights.sort()
    h_ref = upright_heights[len(upright_heights) // 2]
    scale = float(target_standing_height) / float(max(1, h_ref))

    scaled_cells: list[list[Tuple[Image.Image, float]]] = []
    max_left = 0.0
    max_right = 0.0
    max_h = 0
    for r in range(rows):
        row_scaled: list[Tuple[Image.Image, float]] = []
        for c in range(cols):
            im = cropped_cells[r][c]
            nw = max(1, int(round(im.size[0] * scale)))
            nh = max(1, int(round(im.size[1] * scale)))
            res = im.resize((nw, nh), Image.Resampling.LANCZOS)
            ax = anchor_x_of_frame(res, r, rows, anchor_mode)
            max_left = max(max_left, ax)
            max_right = max(max_right, nw - ax)
            max_h = max(max_h, nh)
            row_scaled.append((res, ax))
        scaled_cells.append(row_scaled)

    anchor_offset_x = int(math.ceil(max_left)) + pad_x
    cell_w = anchor_offset_x + int(math.ceil(max_right)) + pad_x
    cell_h = max_h + pad_top + pad_bottom

    sheet = Image.new("RGBA", (cell_w * cols, cell_h * rows), (0, 0, 0, 0))
    for r in range(rows):
        for c in range(cols):
            frame, ax = scaled_cells[r][c]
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
    meta = {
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
    if out_meta is not None:
        out_meta.parent.mkdir(parents=True, exist_ok=True)
        out_meta.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return sheet, meta


def export_sheet_gif(
    sheet: Image.Image,
    meta: dict,
    out_gif: Path,
    team_rgb: Tuple[int, int, int] = (57, 220, 235),
    row_labels: Iterable[str] = ("IDLE", "WALK", "ATTACK", "DEATH"),
) -> None:
    cols, rows = meta["cols"], meta["rows"]
    cw, ch = meta["cell_width"], meta["cell_height"]
    tinted = recolor_faction(sheet, team_rgb)

    preview_w = max(240, cw + 40)
    preview_h = ch + 48
    ground_y = preview_h - 14 - meta.get("bottom_pad_ratio", 0.0) * ch
    labels = list(row_labels)
    durations = [240, 150, 120, 260]
    frames: list[Image.Image] = []
    frame_durations: list[int] = []
    font = ImageFont.load_default()

    for r in range(rows):
        repeats = 2 if r in (1, 2) else 1
        label = labels[r] if r < len(labels) else f"ROW{r}"
        dur = durations[r] if r < len(durations) else 180
        for _ in range(repeats):
            for c in range(cols):
                bg = Image.new("RGBA", (preview_w, preview_h), (14, 22, 33, 255))
                draw = ImageDraw.Draw(bg)
                draw.line([10, int(ground_y), preview_w - 10, int(ground_y)], fill=(*team_rgb, 160), width=2)
                cell = tinted.crop((c * cw, r * ch, (c + 1) * cw, (r + 1) * ch))
                bg.alpha_composite(cell, ((preview_w - cw) // 2, preview_h - 14 - ch))
                draw.text((12, 8), f"{label} [{c+1}/{cols}]", fill=(220, 240, 255, 255), font=font)
                frames.append(bg.convert("RGB"))
                frame_durations.append(dur)

    out_gif.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out_gif, save_all=True, append_images=frames[1:], duration=frame_durations, loop=0)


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
        draw.text(
            (margin + 14, y_cursor + 10),
            f"{unit_id.upper()} {meta['cols']}x{meta['rows']} SPRITE SHEET "
            f"({sheet.size[0]}x{sheet.size[1]}, cell {meta['cell_width']}x{meta['cell_height']})",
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
            ry = y_rows + r * (thumb_h + 12)
            road_y = int(round(ry + thumb_h - pad_b_px))
            label = labels[r] if r < len(labels) else f"ROW{r}"
            draw.text((margin + 14, ry + thumb_h // 2 - 6), label, fill=(160, 190, 210, 255), font=font)
            x_f = margin + 84
            x_e = x_f + tw * meta["cols"] + 36
            draw.line([x_f, road_y, x_f + tw * meta["cols"], road_y], fill=(*faction_a, 130), width=1)
            draw.line([x_e, road_y, x_e + tw * meta["cols"], road_y], fill=(*faction_b, 130), width=1)
            for c in range(meta["cols"]):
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
    elif args.command == "spritesheet":
        meta_path = args.meta if args.meta is not None else args.output.with_suffix(".sheet.json")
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
        if args.gif_out is not None:
            export_sheet_gif(
                sheet,
                meta,
                args.gif_out,
                parse_rgb(args.preview_rgb),
                [s.strip() for s in args.row_labels.split(",") if s.strip()],
            )
        print(json.dumps({"output": str(args.output), "meta": str(meta_path), "sheet_size": list(sheet.size), **meta}, indent=2))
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


if __name__ == "__main__":
    main()
