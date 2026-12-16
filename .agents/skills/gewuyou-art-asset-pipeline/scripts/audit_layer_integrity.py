#!/usr/bin/env python3
"""Product-neutral RGBA layer integrity auditor (S1 black-core, S2 orphan specks, S3 straight cuts, S5 dark halo)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from PIL import Image

OPAQUE_ALPHA_THRESHOLD = 24
BLACK_CORE_RGB_MAX = 3
STANDALONE_SEMI_ALPHA_MAX = 250
STANDALONE_NEIGHBOR_BRIGHT_MIN = 32
REFERENCE_SOURCE_BRIGHT_MIN = 24


def _count_s1_black_core(
    rgba: Image.Image,
    reference: Image.Image | None = None,
) -> tuple[int, str]:
    w, h = rgba.size
    px = rgba.load()

    if reference is not None:
        ref_rgba = reference.convert("RGBA")
        if ref_rgba.size != (w, h):
            raise ValueError(
                f"Reference dimensions {ref_rgba.size} do not match target dimensions {(w, h)}"
            )
        rpx = ref_rgba.load()
        count = 0
        for y in range(h):
            for x in range(w):
                r, g, b, a = px[x, y]
                if a >= OPAQUE_ALPHA_THRESHOLD and r <= BLACK_CORE_RGB_MAX and g <= BLACK_CORE_RGB_MAX and b <= BLACK_CORE_RGB_MAX:
                    mr, mg, mb, ma = rpx[x, y]
                    if ma >= OPAQUE_ALPHA_THRESHOLD and max(mr, mg, mb) >= REFERENCE_SOURCE_BRIGHT_MIN:
                        count += 1
        return count, "reference"

    count = 0
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if not (
                OPAQUE_ALPHA_THRESHOLD <= a <= STANDALONE_SEMI_ALPHA_MAX
                and r <= BLACK_CORE_RGB_MAX
                and g <= BLACK_CORE_RGB_MAX
                and b <= BLACK_CORE_RGB_MAX
            ):
                continue
            has_colored_neighbor = False
            for dy in (-1, 0, 1):
                ny = y + dy
                if ny < 0 or ny >= h:
                    continue
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx = x + dx
                    if 0 <= nx < w:
                        nr, ng, nb, na = px[nx, ny]
                        if na >= OPAQUE_ALPHA_THRESHOLD and max(nr, ng, nb) >= STANDALONE_NEIGHBOR_BRIGHT_MIN:
                            has_colored_neighbor = True
                            break
                if has_colored_neighbor:
                    break
            if has_colored_neighbor:
                count += 1
    return count, "standalone"


def _measure_s2_orphan_specks(
    opaque: list[list[bool]],
    orphan_max_component: int,
) -> tuple[int, int, int]:
    h = len(opaque)
    w = len(opaque[0]) if h > 0 else 0
    visited = [[False] * w for _ in range(h)]
    component_sizes: list[int] = []

    for y in range(h):
        row_op = opaque[y]
        row_vis = visited[y]
        for x in range(w):
            if not row_op[x] or row_vis[x]:
                continue
            stack = [(x, y)]
            row_vis[x] = True
            size = 0
            while stack:
                cx, cy = stack.pop()
                size += 1
                if cx > 0 and opaque[cy][cx - 1] and not visited[cy][cx - 1]:
                    visited[cy][cx - 1] = True
                    stack.append((cx - 1, cy))
                if cx + 1 < w and opaque[cy][cx + 1] and not visited[cy][cx + 1]:
                    visited[cy][cx + 1] = True
                    stack.append((cx + 1, cy))
                if cy > 0 and opaque[cy - 1][cx] and not visited[cy - 1][cx]:
                    visited[cy - 1][cx] = True
                    stack.append((cx, cy - 1))
                if cy + 1 < h and opaque[cy + 1][cx] and not visited[cy + 1][cx]:
                    visited[cy + 1][cx] = True
                    stack.append((cx, cy + 1))
            component_sizes.append(size)

    if len(component_sizes) <= 1:
        return 0, 0, len(component_sizes)

    largest_idx = max(range(len(component_sizes)), key=lambda i: component_sizes[i])
    orphans = [
        sz for idx, sz in enumerate(component_sizes) if idx != largest_idx and sz < orphan_max_component
    ]
    return sum(orphans), len(orphans), len(component_sizes)


def _find_s3_straight_cuts(
    opaque: list[list[bool]],
    min_straight_cut: int,
) -> list[dict[str, Any]]:
    h = len(opaque)
    w = len(opaque[0]) if h > 0 else 0
    cuts: list[dict[str, Any]] = []
    if w < 4 or h < 3:
        return cuts

    # Vertical interior cuts: transitions between (x, y) and (x + 1, y)
    # Strictly exclude canvas border columns (x in (0, w-1) or x+1 in (0, w-1)) and border rows (y in (0, h-1)).
    for x in range(1, w - 2):
        run_ot = 0
        start_ot = 1
        run_to = 0
        start_to = 1
        for y in range(1, h - 1):
            left_op = opaque[y][x]
            right_op = opaque[y][x + 1]
            if left_op and not right_op:
                if run_ot == 0:
                    start_ot = y
                run_ot += 1
            else:
                if run_ot >= min_straight_cut:
                    cuts.append(
                        {
                            "orientation": "vertical",
                            "axis": x,
                            "direction": "opaque_to_transparent",
                            "start": start_ot,
                            "length": run_ot,
                        }
                    )
                run_ot = 0

            if (not left_op) and right_op:
                if run_to == 0:
                    start_to = y
                run_to += 1
            else:
                if run_to >= min_straight_cut:
                    cuts.append(
                        {
                            "orientation": "vertical",
                            "axis": x,
                            "direction": "transparent_to_opaque",
                            "start": start_to,
                            "length": run_to,
                        }
                    )
                run_to = 0

        if run_ot >= min_straight_cut:
            cuts.append(
                {
                    "orientation": "vertical",
                    "axis": x,
                    "direction": "opaque_to_transparent",
                    "start": start_ot,
                    "length": run_ot,
                }
            )
        if run_to >= min_straight_cut:
            cuts.append(
                {
                    "orientation": "vertical",
                    "axis": x,
                    "direction": "transparent_to_opaque",
                    "start": start_to,
                    "length": run_to,
                }
            )

    # Horizontal interior cuts: transitions between (x, y) and (x, y + 1)
    # Strictly exclude canvas border rows (y in (0, h-1) or y+1 in (0, h-1)) and border cols (x in (0, w-1)).
    for y in range(1, h - 2):
        run_ot = 0
        start_ot = 1
        run_to = 0
        start_to = 1
        row_top = opaque[y]
        row_bot = opaque[y + 1]
        for x in range(1, w - 1):
            top_op = row_top[x]
            bot_op = row_bot[x]
            if top_op and not bot_op:
                if run_ot == 0:
                    start_ot = x
                run_ot += 1
            else:
                if run_ot >= min_straight_cut:
                    cuts.append(
                        {
                            "orientation": "horizontal",
                            "axis": y,
                            "direction": "opaque_to_transparent",
                            "start": start_ot,
                            "length": run_ot,
                        }
                    )
                run_ot = 0

            if (not top_op) and bot_op:
                if run_to == 0:
                    start_to = x
                run_to += 1
            else:
                if run_to >= min_straight_cut:
                    cuts.append(
                        {
                            "orientation": "horizontal",
                            "axis": y,
                            "direction": "transparent_to_opaque",
                            "start": start_to,
                            "length": run_to,
                        }
                    )
                run_to = 0

        if run_ot >= min_straight_cut:
            cuts.append(
                {
                    "orientation": "horizontal",
                    "axis": y,
                    "direction": "opaque_to_transparent",
                    "start": start_ot,
                    "length": run_ot,
                }
            )
        if run_to >= min_straight_cut:
            cuts.append(
                {
                    "orientation": "horizontal",
                    "axis": y,
                    "direction": "transparent_to_opaque",
                    "start": start_to,
                    "length": run_to,
                }
            )

    return cuts


def _count_s5_dark_halo(rgba: Image.Image, opaque: list[list[bool]]) -> int:
    w, h = rgba.size
    px = rgba.load()
    count = 0
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a != 0 or r != 0 or g != 0 or b != 0:
                continue
            adj_opaque = False
            for dy in (-1, 0, 1):
                ny = y + dy
                if ny < 0 or ny >= h:
                    continue
                row_op = opaque[ny]
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx = x + dx
                    if 0 <= nx < w and row_op[nx]:
                        adj_opaque = True
                        break
                if adj_opaque:
                    break
            if adj_opaque:
                count += 1
    return count


def audit_image(
    img: Image.Image,
    *,
    reference: Image.Image | None = None,
    max_black_core: int = 0,
    max_orphan_px: int = 40,
    orphan_max_component: int = 24,
    min_straight_cut: int = 28,
    check_dark_halo: bool = False,
) -> dict[str, Any]:
    """Run S1/S2/S3 hard checks and S5 dark-halo check on a single RGBA image."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()
    opaque = [[px[x, y][3] >= OPAQUE_ALPHA_THRESHOLD for x in range(w)] for y in range(h)]

    s1_px, s1_mode = _count_s1_black_core(rgba, reference=reference)
    s2_orphan_px, s2_orphan_components, s2_total_components = _measure_s2_orphan_specks(
        opaque, orphan_max_component=orphan_max_component
    )
    s3_cuts = _find_s3_straight_cuts(opaque, min_straight_cut=min_straight_cut)
    s3_max_cut = max((int(c["length"]) for c in s3_cuts), default=0)
    s5_dark_halo_px = _count_s5_dark_halo(rgba, opaque)

    failures: list[str] = []
    advisories: list[str] = []

    if s1_px > max_black_core:
        failures.append(f"S1 black_core_px={s1_px} > {max_black_core} (mode={s1_mode})")
    if s2_orphan_px > max_orphan_px:
        failures.append(
            f"S2 orphan_px={s2_orphan_px} > {max_orphan_px} "
            f"(orphan_components={s2_orphan_components}, max_component={orphan_max_component})"
        )
    if s3_cuts:
        failures.append(
            f"S3 straight_cuts={len(s3_cuts)} (max_len={s3_max_cut} >= {min_straight_cut})"
        )
    if s5_dark_halo_px > 0:
        msg = f"S5 dark_halo_px={s5_dark_halo_px} (missing alpha bleed on transparent border)"
        if check_dark_halo:
            failures.append(msg)
        else:
            advisories.append(msg)

    return {
        "size": [w, h],
        "s1_black_core_px": s1_px,
        "s1_mode": s1_mode,
        "s2_orphan_px": s2_orphan_px,
        "s2_orphan_components": s2_orphan_components,
        "s2_total_components": s2_total_components,
        "s3_straight_cuts": s3_cuts,
        "s3_straight_cut_count": len(s3_cuts),
        "s3_max_straight_cut_px": s3_max_cut,
        "s5_dark_halo_px": s5_dark_halo_px,
        "s5_strict": check_dark_halo,
        "passed": len(failures) == 0,
        "failures": failures,
        "advisories": advisories,
    }


def audit_file(
    png_path: Path,
    *,
    reference_path: Path | None = None,
    max_black_core: int = 0,
    max_orphan_px: int = 40,
    orphan_max_component: int = 24,
    min_straight_cut: int = 28,
    check_dark_halo: bool = False,
) -> dict[str, Any]:
    with Image.open(png_path) as im:
        ref_im = Image.open(reference_path) if reference_path is not None else None
        try:
            res = audit_image(
                im,
                reference=ref_im,
                max_black_core=max_black_core,
                max_orphan_px=max_orphan_px,
                orphan_max_component=orphan_max_component,
                min_straight_cut=min_straight_cut,
                check_dark_halo=check_dark_halo,
            )
        finally:
            if ref_im is not None:
                ref_im.close()
    res["path"] = str(png_path)
    return res


def _format_human(report: dict[str, Any]) -> str:
    status = "PASS" if report["passed"] else "FAIL"
    lines = [
        f"[{status}] {report.get('path', '<image>')} ({report['size'][0]}x{report['size'][1]}): "
        f"S1={report['s1_black_core_px']} ({report['s1_mode']}), "
        f"S2={report['s2_orphan_px']}px/{report['s2_orphan_components']}comp, "
        f"S3={report['s3_straight_cut_count']} (max={report['s3_max_straight_cut_px']}px), "
        f"S5={report['s5_dark_halo_px']}px"
    ]
    for f in report["failures"]:
        lines.append(f"  FAIL: {f}")
    for a in report["advisories"]:
        lines.append(f"  ADVISORY: {a}")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit transparent RGBA PNG layers for S1 black-core, S2 orphan specks, S3 interior straight cuts, and S5 dark halo."
    )
    parser.add_argument("target", type=Path, help="Single PNG file or directory containing *.png files.")
    parser.add_argument("--reference", type=Path, default=None, help="Optional reference master PNG for S1 comparison.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON report.")
    parser.add_argument("--max-black-core", type=int, default=0, help="Max allowed S1 black-core pixels (default: 0).")
    parser.add_argument("--max-orphan-px", type=int, default=40, help="Max allowed S2 orphan speck pixels (default: 40).")
    parser.add_argument(
        "--orphan-max-component",
        type=int,
        default=24,
        help="4-connected component pixel area threshold below which islands count as orphan specks (default: 24).",
    )
    parser.add_argument(
        "--min-straight-cut",
        type=int,
        default=28,
        help="Minimum interior straight boundary transition run length to flag S3 (default: 28).",
    )
    parser.add_argument(
        "--check-dark-halo",
        action="store_true",
        help="Treat S5 dark transparent edge halo pixels (>0) as a hard failure.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    target: Path = args.target
    if not target.exists():
        print(f"Error: target path does not exist: {target}", file=sys.stderr)
        return 1

    if target.is_dir():
        files = sorted(p for p in target.glob("*.png") if p.is_file())
        if not files:
            print(f"Error: no *.png files found in directory: {target}", file=sys.stderr)
            return 1
    else:
        files = [target]

    reports: list[dict[str, Any]] = []
    all_passed = True
    for png_path in files:
        try:
            rep = audit_file(
                png_path,
                reference_path=args.reference,
                max_black_core=args.max_black_core,
                max_orphan_px=args.max_orphan_px,
                orphan_max_component=args.orphan_max_component,
                min_straight_cut=args.min_straight_cut,
                check_dark_halo=args.check_dark_halo,
            )
        except Exception as exc:  # noqa: BLE001
            all_passed = False
            rep = {
                "path": str(png_path),
                "passed": False,
                "error": str(exc),
                "failures": [str(exc)],
                "advisories": [],
            }
        else:
            if not rep["passed"]:
                all_passed = False
        reports.append(rep)

    if args.as_json:
        payload: Any = reports[0] if len(reports) == 1 and target.is_file() else {
            "target": str(target),
            "passed": all_passed,
            "file_count": len(reports),
            "files": reports,
        }
        print(json.dumps(payload, indent=2))
    else:
        for rep in reports:
            if "error" in rep:
                print(f"[FAIL] {rep['path']}: {rep['error']}")
            else:
                print(_format_human(rep))

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
