#!/usr/bin/env python3
"""Deterministic mesh, loop, blink, breath, underlap, and host-parity auditor for portrait_rig.json.

100% pure Python 3 standard library (zero third-party dependencies).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys


VALID_SWAY_MODES = {"rigid", "linear", "strand_flow", "spline_flow"}
EPS = 1e-6


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _rotate_px(x: float, y: float, px: float, py: float, angle_rad: float) -> tuple[float, float]:
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    dx = x - px
    dy = y - py
    return px + dx * c - dy * s, py + dx * s + dy * c


def _layer_bounds(layer: dict) -> tuple[float, float, float, float]:
    raw = layer.get("bounds")
    if isinstance(raw, (list, tuple)) and len(raw) == 4 and all(_is_number(v) for v in raw):
        return float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])
    return 0.1, 0.1, 0.9, 0.9


def _pin_root(layer: dict) -> tuple[float, float]:
    pin = layer.get("pin") or {}
    return float(pin.get("x0", 0.5)), float(pin.get("y0", 0.2))


def eval_vertex(
    layer: dict,
    u: float,
    v: float,
    phase: float,
    canvas_w: float,
    canvas_h: float,
) -> tuple[float, float]:
    """Evaluate deformed pixel coordinates (x_px, y_px) of UV point (u, v) at loop phase in [0, 1]."""
    pin = layer.get("pin") or {}
    x0 = float(pin.get("x0", 0.5))
    y0 = float(pin.get("y0", 0.2))
    x1 = float(pin.get("x1", x0))
    y1 = float(pin.get("y1", min(1.0, y0 + 0.5)))
    fixed_r = float(pin.get("fixedRadius", 0.0))
    infl_r = float(pin.get("influenceRadius", 0.0))

    du = u - x0
    dv = v - y0
    dist = math.hypot(du, dv)
    ax = x1 - x0
    ay = y1 - y0
    axis_len = math.hypot(ax, ay)
    if axis_len > EPS:
        tx, ty = ax / axis_len, ay / axis_len
    else:
        tx, ty = 0.0, 1.0
    nx, ny = -ty, tx

    if infl_r > fixed_r + 1e-9:
        raw_w = _clamp((dist - fixed_r) / (infl_r - fixed_r), 0.0, 1.0)
        weight = raw_w * raw_w * (3.0 - 2.0 * raw_w)
    elif axis_len > EPS:
        along = _clamp((du * ax + dv * ay) / (axis_len * axis_len), 0.0, 1.0)
        weight = along * along * (3.0 - 2.0 * along)
    else:
        weight = 0.0

    dx_u = 0.0
    dy_u = 0.0

    sway = layer.get("sway") or {}
    mode = sway.get("mode", "rigid")
    amp = float(sway.get("amplitude", 0.0))
    wave_freq = float(sway.get("waveFreq", 1.0))
    s_period = float(sway.get("periodMult", 1))
    s_phase = float(sway.get("phaseOffset", 0.0))
    dir_rad = math.radians(float(sway.get("directionDeg", 0.0)))

    if mode == "linear" and amp != 0.0:
        theta = 2.0 * math.pi * s_period * phase + s_phase
        disp = amp * weight * math.sin(theta)
        dx_u += disp * math.cos(dir_rad)
        dy_u += disp * math.sin(dir_rad)
    elif mode == "strand_flow" and amp != 0.0:
        irreg = float(sway.get("irregularity", 0.0))
        spread = float(sway.get("strandSpread", 1.0))
        perp = du * nx + dv * ny
        along_d = max(0.0, du * tx + dv * ty)
        theta = (
            2.0 * math.pi * s_period * phase
            + s_phase
            - 2.0 * math.pi * wave_freq * along_d
            + 2.0 * math.pi * spread * perp
        )
        disp = amp * weight * (math.sin(theta) + 0.35 * irreg * math.sin(2.0 * theta + 0.7))
        dx_u += disp * math.cos(dir_rad)
        dy_u += disp * math.sin(dir_rad)
    elif mode == "spline_flow" and amp != 0.0:
        theta = 2.0 * math.pi * s_period * phase + s_phase - 2.0 * math.pi * wave_freq * dist
        n_disp = amp * weight * math.sin(theta)
        t_disp = 0.8 * amp * weight * math.cos(theta)
        c_dir = math.cos(dir_rad)
        s_dir = math.sin(dir_rad)
        rnx, rny = nx * c_dir - ny * s_dir, nx * s_dir + ny * c_dir
        rtx, rty = tx * c_dir - ty * s_dir, tx * s_dir + ty * c_dir
        dx_u += n_disp * rnx + t_disp * rtx
        dy_u += n_disp * rny + t_disp * rty

    cb = layer.get("chestBounce")
    if isinstance(cb, dict) and cb:
        cx = float(cb.get("cx", 0.5))
        cy = float(cb.get("cy", 0.5))
        rx = float(cb.get("rx", 0.035))
        ry = float(cb.get("ry", 0.035))
        lift = float(cb.get("breathLift", 0.0))
        jiggle = float(cb.get("jiggleAmp", 0.0))
        swell = float(cb.get("breathSwell", 0.0))
        cb_period = float(cb.get("periodMult", 1))
        cb_phase = float(cb.get("phaseOffset", 0.0))
        cb_theta = 2.0 * math.pi * cb_period * phase + cb_phase
        if rx > 1e-9 and ry > 1e-9:
            r2 = ((u - cx) / rx) ** 2 + ((v - cy) / ry) ** 2
            gauss = math.exp(-0.5 * min(r2, 700.0))
            dy_u += gauss * (-lift * math.sin(cb_theta) - jiggle * math.sin(2.0 * cb_theta - 0.4))
        if swell != 0.0:
            s_factor = swell * math.sin(cb_theta)
            dx_u += s_factor * (u - cx)
            dy_u += s_factor * (v - cy)

    x_px = (u + dx_u) * canvas_w
    y_px = (v + dy_u) * canvas_h

    motion = layer.get("motion") or {}
    pend_deg = float(motion.get("pendulumDeg", 0.0))
    m_period = float(motion.get("periodMult", 1))
    m_phase = float(motion.get("phaseOffset", 0.0))
    m_theta = 2.0 * math.pi * m_period * phase + m_phase
    if pend_deg != 0.0:
        ang = math.radians(pend_deg) * math.sin(m_theta)
        x_px, y_px = _rotate_px(x_px, y_px, x0 * canvas_w, y0 * canvas_h, ang)
    if motion.get("floatEnabled"):
        float_amp = float(motion.get("floatAmp", 0.005))
        y_px += float_amp * canvas_h * math.sin(m_theta)

    pp = layer.get("parentPivot")
    if isinstance(pp, dict) and pp:
        p_deg = float(pp.get("pendulumDeg", 0.0))
        p_period = float(pp.get("periodMult", 1))
        p_phase = float(pp.get("phaseOffset", 0.0))
        px = float(pp.get("x", 0.5)) * canvas_w
        py = float(pp.get("y", 0.5)) * canvas_h
        if p_deg != 0.0:
            p_ang = math.radians(p_deg) * math.sin(2.0 * math.pi * p_period * phase + p_phase)
            x_px, y_px = _rotate_px(x_px, y_px, px, py, p_ang)

    return x_px, y_px


def _max_lever_px(
    bounds: tuple[float, float, float, float],
    pivot_u: float,
    pivot_v: float,
    canvas_w: float,
    canvas_h: float,
) -> float:
    x0, y0, x1, y1 = bounds
    px = pivot_u * canvas_w
    py = pivot_v * canvas_h
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return max(math.hypot(cx * canvas_w - px, cy * canvas_h - py) for cx, cy in corners)


def compute_max_disp_px(layer: dict, canvas_w: float, canvas_h: float) -> float:
    """Compute additive worst-case theoretical displacement in pixels for Gate U."""
    if layer.get("kind") == "background":
        return 0.0

    scale = max(canvas_w, canvas_h)
    bounds = _layer_bounds(layer)
    pin_u, pin_v = _pin_root(layer)

    sway = layer.get("sway") or {}
    mode = sway.get("mode", "rigid")
    amp = abs(float(sway.get("amplitude", 0.0)))
    if mode == "rigid":
        sway_px = 0.0
    elif mode == "strand_flow":
        irreg = abs(float(sway.get("irregularity", 0.0)))
        sway_px = amp * (1.0 + 0.35 * irreg) * scale
    else:
        sway_px = amp * scale

    motion = layer.get("motion") or {}
    pend_deg = abs(float(motion.get("pendulumDeg", 0.0)))
    pend_px = math.radians(pend_deg) * _max_lever_px(bounds, pin_u, pin_v, canvas_w, canvas_h)
    float_px = abs(float(motion.get("floatAmp", 0.005))) * canvas_h if motion.get("floatEnabled") else 0.0

    pp = layer.get("parentPivot")
    if isinstance(pp, dict) and pp:
        p_deg = abs(float(pp.get("pendulumDeg", 0.0)))
        p_u = float(pp.get("x", 0.5))
        p_v = float(pp.get("y", 0.5))
        parent_px = math.radians(p_deg) * _max_lever_px(bounds, p_u, p_v, canvas_w, canvas_h)
    else:
        parent_px = 0.0

    cb = layer.get("chestBounce")
    if isinstance(cb, dict) and cb:
        chest_px = (
            abs(float(cb.get("breathLift", 0.0)))
            + abs(float(cb.get("jiggleAmp", 0.0)))
            + 0.5 * abs(float(cb.get("breathSwell", 0.0)))
        ) * canvas_h
    else:
        chest_px = 0.0

    return sway_px + pend_px + parent_px + float_px + chest_px


def _normalize_parent_pivot(layer: dict) -> dict | None:
    pp = layer.get("parentPivot")
    if not isinstance(pp, dict) or not pp:
        return None
    return {
        "x": float(pp.get("x", 0.5)),
        "y": float(pp.get("y", 0.5)),
        "pendulumDeg": float(pp.get("pendulumDeg", 0.0)),
        "periodMult": pp.get("periodMult", 1),
        "phaseOffset": float(pp.get("phaseOffset", 0.0)),
    }


def _check_host_parity(child: dict, host: dict, label: str) -> list[str]:
    issues: list[str] = []
    cx0, cy0 = _pin_root(child)
    hx0, hy0 = _pin_root(host)
    if abs(cx0 - hx0) > EPS or abs(cy0 - hy0) > EPS:
        issues.append(f"{label}: pin root ({cx0:.4f}, {cy0:.4f}) != host ({hx0:.4f}, {hy0:.4f})")

    cm = child.get("motion") or {}
    hm = host.get("motion") or {}
    if abs(float(cm.get("pendulumDeg", 0.0)) - float(hm.get("pendulumDeg", 0.0))) > EPS:
        issues.append(
            f"{label}: motion.pendulumDeg {cm.get('pendulumDeg', 0.0)} != host {hm.get('pendulumDeg', 0.0)}"
        )
    if abs(float(cm.get("phaseOffset", 0.0)) - float(hm.get("phaseOffset", 0.0))) > EPS:
        issues.append(
            f"{label}: motion.phaseOffset {cm.get('phaseOffset', 0.0)} != host {hm.get('phaseOffset', 0.0)}"
        )
    if cm.get("periodMult", 1) != hm.get("periodMult", 1):
        issues.append(
            f"{label}: motion.periodMult {cm.get('periodMult', 1)} != host {hm.get('periodMult', 1)}"
        )

    cpp = _normalize_parent_pivot(child)
    hpp = _normalize_parent_pivot(host)
    if (cpp is None) != (hpp is None):
        issues.append(f"{label}: parentPivot presence differs from host")
    elif cpp is not None and hpp is not None:
        for key in ("x", "y", "pendulumDeg", "phaseOffset"):
            if abs(cpp[key] - hpp[key]) > EPS:
                issues.append(f"{label}: parentPivot.{key} {cpp[key]} != host {hpp[key]}")
        if cpp["periodMult"] != hpp["periodMult"]:
            issues.append(f"{label}: parentPivot.periodMult {cpp['periodMult']} != host {hpp['periodMult']}")
    return issues


def _build_grid_mesh(bounds: tuple[float, float, float, float], grid: int, canvas_w: float, canvas_h: float):
    x0, y0, x1, y1 = bounds
    cols = grid + 1
    uvs: list[tuple[float, float]] = []
    for j in range(cols):
        v = y0 + (y1 - y0) * (j / grid)
        for i in range(cols):
            u = x0 + (x1 - x0) * (i / grid)
            uvs.append((u, v))

    triangles: list[tuple[int, int, int]] = []
    edge_set: set[tuple[int, int]] = set()
    for j in range(grid):
        for i in range(grid):
            p00 = j * cols + i
            p10 = p00 + 1
            p01 = p00 + cols
            p11 = p01 + 1
            triangles.append((p00, p10, p11))
            triangles.append((p00, p11, p01))
            for a, b in ((p00, p10), (p10, p11), (p11, p01), (p01, p00), (p00, p11)):
                edge_set.add((a, b) if a < b else (b, a))

    edges: list[tuple[int, int, float]] = []
    for a, b in sorted(edge_set):
        ua, va = uvs[a]
        ub, vb = uvs[b]
        rest_len = math.hypot((ub - ua) * canvas_w, (vb - va) * canvas_h)
        edges.append((a, b, rest_len))
    return uvs, triangles, edges


def audit_rig(rig: dict, phases: int = 12, grid: int = 12) -> dict:
    """Run all hard gates (A, B, C, F, U, S6) and Advisory Gate G on a parsed rig dictionary."""
    canvas_w = float(rig.get("canvasWidth", 1024))
    canvas_h = float(rig.get("canvasHeight", 1024))
    layers = rig.get("layers")
    if not isinstance(layers, list):
        raise ValueError("rig.layers must be a list")

    qa = rig.get("qa") if isinstance(rig.get("qa"), dict) else {}
    layer_by_id: dict[str, dict] = {}
    for idx, layer in enumerate(layers):
        if isinstance(layer, dict) and layer.get("id"):
            layer_by_id[str(layer["id"])] = layer
        elif isinstance(layer, dict):
            layer_by_id[f"layer_{idx}"] = layer

    # Gate A: Mesh Fold & Stretch + spline_flow stability
    gate_a_failures: list[str] = []
    gate_a_metrics: dict[str, dict] = {}
    for layer in layers:
        lid = str(layer.get("id", "<unnamed>"))
        if layer.get("kind") == "background":
            continue
        sway = layer.get("sway") or {}
        mode = sway.get("mode", "rigid")
        if mode not in VALID_SWAY_MODES:
            gate_a_failures.append(f"{lid}: invalid sway.mode '{mode}'")
            continue

        bounds = _layer_bounds(layer)
        if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
            gate_a_failures.append(f"{lid}: invalid bounds {bounds}")
            continue

        if mode == "spline_flow":
            amp = abs(float(sway.get("amplitude", 0.0)))
            wave_freq = abs(float(sway.get("waveFreq", 1.0)))
            instability = amp * 2.0 * math.pi * wave_freq
            if instability >= 0.30:
                gate_a_failures.append(
                    f"{lid}: spline_flow instability amplitude*2*pi*waveFreq={instability:.4f} >= 0.30"
                )

        uvs, triangles, edges = _build_grid_mesh(bounds, grid, canvas_w, canvas_h)
        total_flips = 0
        min_stretch = float("inf")
        max_stretch = 0.0

        for step in range(phases):
            t = step / phases
            pts = [eval_vertex(layer, u, v, t, canvas_w, canvas_h) for u, v in uvs]
            for ia, ib, ic in triangles:
                xa, ya = pts[ia]
                xb, yb = pts[ib]
                xc, yc = pts[ic]
                signed_area2 = (xb - xa) * (yc - ya) - (yb - ya) * (xc - xa)
                if signed_area2 <= 0.0:
                    total_flips += 1
            for ia, ib, rest_len in edges:
                if rest_len <= 1e-9:
                    continue
                xa, ya = pts[ia]
                xb, yb = pts[ib]
                ratio = math.hypot(xb - xa, yb - ya) / rest_len
                if ratio < min_stretch:
                    min_stretch = ratio
                if ratio > max_stretch:
                    max_stretch = ratio

        if min_stretch == float("inf"):
            min_stretch = 1.0
            max_stretch = 1.0

        gate_a_metrics[lid] = {
            "flips": total_flips,
            "minStretch": round(min_stretch, 4),
            "maxStretch": round(max_stretch, 4),
        }
        if total_flips > 0:
            gate_a_failures.append(f"{lid}: detected {total_flips} flipped triangle(s) across {phases} phases")
        if min_stretch < 0.65 or max_stretch > 1.35:
            gate_a_failures.append(
                f"{lid}: edge stretch [{min_stretch:.4f}, {max_stretch:.4f}] outside [0.65, 1.35]"
            )

    # Gate B: Seamless Loop
    gate_b_failures: list[str] = []
    for layer in layers:
        lid = str(layer.get("id", "<unnamed>"))
        for block_name in ("sway", "motion", "chestBounce", "parentPivot", "pulse"):
            block = layer.get(block_name)
            if isinstance(block, dict) and "periodMult" in block:
                pm = block["periodMult"]
                if not _is_positive_int(pm):
                    gate_b_failures.append(f"{lid}: {block_name}.periodMult={pm!r} must be a positive integer")

        if layer.get("kind") == "background":
            continue
        bounds = _layer_bounds(layer)
        if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
            continue
        uvs, _, _ = _build_grid_mesh(bounds, min(grid, 4), canvas_w, canvas_h)
        max_wrap_err = 0.0
        for u, v in uvs:
            p0 = eval_vertex(layer, u, v, 0.0, canvas_w, canvas_h)
            p1 = eval_vertex(layer, u, v, 1.0, canvas_w, canvas_h)
            err = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if err > max_wrap_err:
                max_wrap_err = err
        if max_wrap_err > 1e-5:
            gate_b_failures.append(f"{lid}: loop wrap discontinuity {max_wrap_err:.6f}px > 1e-5")

    # Gate C: Blink Lock
    gate_c_failures: list[str] = []
    default_head = next((l for l in layers if l.get("role") == "head"), None)
    for layer in layers:
        if layer.get("kind") != "blink":
            continue
        lid = str(layer.get("id", "<unnamed>"))
        sway = layer.get("sway") or {}
        if sway.get("mode", "rigid") != "rigid":
            gate_c_failures.append(f"{lid}: blink sway.mode must be 'rigid'")
        if abs(float(sway.get("amplitude", 0.0))) > EPS:
            gate_c_failures.append(f"{lid}: blink sway.amplitude must be 0")

        blink_cfg = layer.get("blink")
        if not isinstance(blink_cfg, dict):
            gate_c_failures.append(f"{lid}: missing blink configuration block")
            continue
        ellipses = blink_cfg.get("eyeEllipses")
        if not isinstance(ellipses, list) or len(ellipses) == 0:
            gate_c_failures.append(f"{lid}: blink.eyeEllipses must be a non-empty list")
        dur = blink_cfg.get("blinkDurationSec")
        if not _is_number(dur) or not (0.08 <= float(dur) <= 0.30):
            gate_c_failures.append(f"{lid}: blink.blinkDurationSec={dur!r} must be within [0.08, 0.30]")

        head_id = blink_cfg.get("headLayerId")
        head_layer = layer_by_id.get(str(head_id)) if head_id else default_head
        if head_layer is None:
            gate_c_failures.append(f"{lid}: target head layer '{head_id or 'role=head'}' not found")
        else:
            gate_c_failures.extend(_check_host_parity(layer, head_layer, f"blink '{lid}' vs head '{head_layer.get('id')}'"))

    # Gate F: Chest Breath Isolation
    gate_f_failures: list[str] = []
    gate_f_max_protected: dict[str, float] = {}
    protected_points = qa.get("protectedPoints") if isinstance(qa.get("protectedPoints"), list) else []
    for layer in layers:
        cb = layer.get("chestBounce")
        if not isinstance(cb, dict) or not cb:
            continue
        lid = str(layer.get("id", "<unnamed>"))
        swell = float(cb.get("breathSwell", 0.0))
        rx = float(cb.get("rx", 0.0))
        ry = float(cb.get("ry", 0.0))
        if abs(swell) > 1e-9:
            gate_f_failures.append(f"{lid}: chestBounce.breathSwell={swell} must be 0")
        if rx <= 0.0 or rx > 0.040 + 1e-9:
            gate_f_failures.append(f"{lid}: chestBounce.rx={rx} must be in (0, 0.040]")
        if ry <= 0.0 or ry > 0.038 + 1e-9:
            gate_f_failures.append(f"{lid}: chestBounce.ry={ry} must be in (0, 0.038]")

        for pt in protected_points:
            if not isinstance(pt, dict):
                continue
            if pt.get("layerId") and str(pt["layerId"]) != lid:
                continue
            pt_name = str(pt.get("name", "protected_point"))
            pu = float(pt.get("x", 0.5))
            pv = float(pt.get("y", 0.5))
            rx_px, ry_px = pu * canvas_w, pv * canvas_h
            max_disp = 0.0
            for step in range(phases):
                t = step / phases
                x_px, y_px = eval_vertex(layer, pu, pv, t, canvas_w, canvas_h)
                disp = math.hypot(x_px - rx_px, y_px - ry_px)
                if disp > max_disp:
                    max_disp = disp
            gate_f_max_protected[f"{lid}:{pt_name}"] = round(max_disp, 4)
            if max_disp >= 0.2:
                gate_f_failures.append(
                    f"{lid}: protected point '{pt_name}' displaced {max_disp:.4f}px >= 0.2px"
                )

    # Gate U: Underlap Budget
    gate_u_failures: list[str] = []
    max_disp_map: dict[str, float] = {}
    for layer in layers:
        lid = str(layer.get("id", "<unnamed>"))
        max_disp_map[lid] = compute_max_disp_px(layer, canvas_w, canvas_h)

    for layer in layers:
        lid = str(layer.get("id", "<unnamed>"))
        occluded_by = layer.get("occludedBy")
        if not isinstance(occluded_by, list) or not occluded_by:
            continue
        upper_disps: list[float] = []
        for upper_id in occluded_by:
            uid = str(upper_id)
            if uid not in max_disp_map:
                gate_u_failures.append(f"{lid}: occludedBy references unknown layer '{uid}'")
            else:
                upper_disps.append(max_disp_map[uid])
        if upper_disps:
            required = max(upper_disps) * 1.5
            actual = float(layer.get("underlapPx", 0.0)) if _is_number(layer.get("underlapPx")) else 0.0
            if actual + 1e-9 < required:
                gate_u_failures.append(
                    f"{lid}: underlapPx={actual:.2f} < required {required:.2f} (1.5x max upper disp {max(upper_disps):.2f}px)"
                )

    # Gate S6: Accessory Host Parity
    gate_s6_failures: list[str] = []
    accessory_pairs = qa.get("accessoryPairs") if isinstance(qa.get("accessoryPairs"), list) else []
    for pair in accessory_pairs:
        if not isinstance(pair, dict):
            continue
        acc_id = str(pair.get("accessory", ""))
        host_id = str(pair.get("host", ""))
        acc_layer = layer_by_id.get(acc_id)
        host_layer = layer_by_id.get(host_id)
        if acc_layer is None:
            gate_s6_failures.append(f"accessory '{acc_id}' not found")
            continue
        if host_layer is None:
            gate_s6_failures.append(f"accessory '{acc_id}' host '{host_id}' not found")
            continue
        gate_s6_failures.extend(_check_host_parity(acc_layer, host_layer, f"accessory '{acc_id}' vs host '{host_id}'"))

    # Advisory Gate G (non-blocking)
    advisory_warnings: list[str] = []
    camera = rig.get("camera")
    if isinstance(camera, dict) and camera.get("enabled"):
        advisory_warnings.append("camera.enabled is true; disable global camera sway to prevent seasick UI drift")

    part_count = sum(1 for layer in layers if layer.get("kind") != "background")
    if part_count > 24:
        advisory_warnings.append(f"non-background layer count is {part_count} > 24 recommended cap")

    for layer in layers:
        lid = str(layer.get("id", "<unnamed>"))
        role = str(layer.get("role", ""))
        motion = layer.get("motion") or {}
        if (role in {"body", "head", "weapon"} or role.startswith("weapon")) and motion.get("floatEnabled"):
            advisory_warnings.append(f"{lid}: floatEnabled is true on core role '{role}'")
        if role == "head" and abs(float(motion.get("pendulumDeg", 0.0))) > 1.5 + 1e-9:
            advisory_warnings.append(f"{lid}: head pendulumDeg={motion.get('pendulumDeg')} exceeds 1.5 deg advisory cap")

    gates = {
        "A": {"name": "Mesh Fold & Stretch", "passed": len(gate_a_failures) == 0, "failures": gate_a_failures, "metrics": gate_a_metrics},
        "B": {"name": "Seamless Loop", "passed": len(gate_b_failures) == 0, "failures": gate_b_failures},
        "C": {"name": "Blink Lock", "passed": len(gate_c_failures) == 0, "failures": gate_c_failures},
        "F": {"name": "Chest Breath Isolation", "passed": len(gate_f_failures) == 0, "failures": gate_f_failures, "protectedPointsPx": gate_f_max_protected},
        "U": {"name": "Underlap Budget", "passed": len(gate_u_failures) == 0, "failures": gate_u_failures, "maxDispPx": {k: round(v, 2) for k, v in max_disp_map.items()}},
        "S6": {"name": "Accessory Host Parity", "passed": len(gate_s6_failures) == 0, "failures": gate_s6_failures},
        "G": {"name": "Advisory Stability", "passed": True, "warnings": advisory_warnings},
    }
    passed = all(gates[key]["passed"] for key in ("A", "B", "C", "F", "U", "S6"))
    return {
        "passed": passed,
        "canvas": {"width": int(canvas_w), "height": int(canvas_h)},
        "phases": phases,
        "grid": grid,
        "layerCount": len(layers),
        "gates": gates,
    }


def _format_text_report(report: dict) -> str:
    lines = [
        f"Portrait Rig Audit: {'PASS' if report['passed'] else 'FAIL'} "
        f"(canvas={report['canvas']['width']}x{report['canvas']['height']}, "
        f"layers={report['layerCount']}, phases={report['phases']}, grid={report['grid']}x{report['grid']})"
    ]
    for key in ("A", "B", "C", "F", "U", "S6"):
        gate = report["gates"][key]
        status = "PASS" if gate["passed"] else "FAIL"
        lines.append(f"  [Gate {key}] {gate['name']}: {status}")
        for failure in gate["failures"]:
            lines.append(f"    - {failure}")
    advisory = report["gates"]["G"]
    if advisory["warnings"]:
        lines.append(f"  [Gate G] {advisory['name']}: {len(advisory['warnings'])} warning(s)")
        for warning in advisory["warnings"]:
            lines.append(f"    ! {warning}")
    else:
        lines.append(f"  [Gate G] {advisory['name']}: OK")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit a zero-SDK portrait_rig.json against Gates A, B, C, F, U, S6, and advisory G.")
    parser.add_argument("rig_path", type=Path, help="Path to portrait_rig.json")
    parser.add_argument("--phases", type=int, default=12, help="Number of evenly spaced loop phases to evaluate (default: 12)")
    parser.add_argument("--grid", type=int, default=12, help="Mesh grid resolution per axis (default: 12)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.phases < 1 or args.grid < 1:
        print("Error: --phases and --grid must be >= 1", file=sys.stderr)
        return 1

    try:
        rig = json.loads(args.rig_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Error reading {args.rig_path}: {exc}", file=sys.stderr)
        return 1

    if not isinstance(rig, dict):
        print("Error: portrait_rig.json root must be a JSON object", file=sys.stderr)
        return 1

    report = audit_rig(rig, phases=args.phases, grid=args.grid)
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_format_text_report(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
