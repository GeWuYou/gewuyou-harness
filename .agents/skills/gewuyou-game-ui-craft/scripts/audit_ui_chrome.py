#!/usr/bin/env python3
"""Deterministic pixel & margin audit for 9-slice UI chrome PNGs (UIB001 / UIB003 / UIB005).

Checks each PNG against:
  1. 4-edge visibility (UIB001 / UIB003): outer 2px strip across the 25%..75% midpoint
     band on top, bottom, left, and right edges, alpha-composited over --bg-rgb, must
     exceed --min-edge-delta mean Euclidean RGB distance from --bg-rgb.
  2. Horizontal symmetry (UIB001): outer 2px left edge vs mirrored outer 2px right edge
     across the 25%..75% midpoint band must have mean RGB channel diff <= --symmetry-tol.
  3. Vertical edge closure parity (UIB001 / UIB003): both top and bottom outer 2px
     midpoint strips must have opaque coverage >= 90% (permits directional top-lit bevel
     brightness differences while ensuring neither edge is open or vanished).
  4. Margin bounds (UIB005, when --margins L,T,R,B is provided): L + R < width and
     T + B < height with non-negative margins.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

from PIL import Image

OPAQUE_ALPHA_THRESHOLD = 200
MIN_VERTICAL_OPAQUE_COVERAGE = 0.90
EDGE_STRIP_PX = 2


def parse_rgb(value: str) -> tuple[int, int, int]:
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("--bg-rgb must be three comma-separated integers (R,G,B)")
    try:
        rgb = tuple(int(p) for p in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--bg-rgb components must be integers") from exc
    if any(c < 0 or c > 255 for c in rgb):
        raise argparse.ArgumentTypeError("--bg-rgb components must be in 0..255")
    return rgb  # type: ignore[return-value]


def parse_margins(value: str) -> tuple[int, int, int, int]:
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("--margins must be four comma-separated integers (L,T,R,B)")
    try:
        margins = tuple(int(p) for p in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--margins components must be integers") from exc
    if any(m < 0 for m in margins):
        raise argparse.ArgumentTypeError("--margins components must be >= 0")
    return margins  # type: ignore[return-value]


def _mid_band(length: int) -> range:
    start = int(length * 0.25)
    end = max(start + 1, int(length * 0.75))
    end = min(end, length)
    return range(start, end)


def _composite_rgb(
    pixel: tuple[int, int, int, int],
    bg_rgb: tuple[int, int, int],
) -> tuple[float, float, float]:
    r, g, b, a = pixel
    alpha = a / 255.0
    inv = 1.0 - alpha
    return (
        r * alpha + bg_rgb[0] * inv,
        g * alpha + bg_rgb[1] * inv,
        b * alpha + bg_rgb[2] * inv,
    )


def _rgb_distance(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def audit_png(
    path: Path,
    *,
    bg_rgb: tuple[int, int, int] = (21, 23, 28),
    symmetry_tol: float = 8.0,
    min_edge_delta: float = 8.0,
    margins: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    with Image.open(path) as raw:
        img = raw.convert("RGBA")
        width, height = img.size
        pixels = img.load()

    failures: list[dict[str, str]] = []
    if width < EDGE_STRIP_PX * 2 or height < EDGE_STRIP_PX * 2:
        failures.append(
            {
                "gate": "UIB001",
                "message": f"Image too small ({width}x{height}); requires at least {EDGE_STRIP_PX * 2}x{EDGE_STRIP_PX * 2}",
            }
        )
        return {
            "path": str(path),
            "width": width,
            "height": height,
            "passed": False,
            "metrics": {},
            "failures": failures,
        }

    x_band = _mid_band(width)
    y_band = _mid_band(height)
    bg_f = (float(bg_rgb[0]), float(bg_rgb[1]), float(bg_rgb[2]))

    edge_coords: dict[str, list[tuple[int, int]]] = {
        "top": [(x, y) for y in range(0, EDGE_STRIP_PX) for x in x_band],
        "bottom": [(x, y) for y in range(height - EDGE_STRIP_PX, height) for x in x_band],
        "left": [(x, y) for x in range(0, EDGE_STRIP_PX) for y in y_band],
        "right": [(x, y) for x in range(width - EDGE_STRIP_PX, width) for y in y_band],
    }

    edge_deltas: dict[str, float] = {}
    edge_opaque_coverage: dict[str, float] = {}

    for edge_name, coords in edge_coords.items():
        total_dist = 0.0
        opaque_count = 0
        for x, y in coords:
            rgba = pixels[x, y]
            if rgba[3] >= OPAQUE_ALPHA_THRESHOLD:
                opaque_count += 1
            comp = _composite_rgb(rgba, bg_rgb)
            total_dist += _rgb_distance(comp, bg_f)
        count = len(coords)
        edge_deltas[edge_name] = round(total_dist / count, 3)
        edge_opaque_coverage[edge_name] = round(opaque_count / count, 4)

    # 1. UIB001 / UIB003: 4-edge visibility against background
    for edge_name, delta in edge_deltas.items():
        if delta < min_edge_delta:
            failures.append(
                {
                    "gate": "UIB001",
                    "message": (
                        f"{edge_name} edge mean RGB delta {delta:.2f} < min_edge_delta "
                        f"{min_edge_delta:.2f} against bg {bg_rgb}"
                    ),
                }
            )

    # 2. UIB001: Horizontal symmetry (mirror outer 2px left vs outer 2px right in 0..w-1)
    sym_diff_total = 0.0
    sym_pairs = 0
    for y in y_band:
        for offset in range(EDGE_STRIP_PX):
            left_px = _composite_rgb(pixels[offset, y], bg_rgb)
            right_px = _composite_rgb(pixels[width - 1 - offset, y], bg_rgb)
            channel_diff = (
                abs(left_px[0] - right_px[0])
                + abs(left_px[1] - right_px[1])
                + abs(left_px[2] - right_px[2])
            ) / 3.0
            sym_diff_total += channel_diff
            sym_pairs += 1
    horizontal_symmetry_diff = round(sym_diff_total / sym_pairs, 3)
    if horizontal_symmetry_diff > symmetry_tol:
        failures.append(
            {
                "gate": "UIB001",
                "message": (
                    f"Horizontal edge symmetry diff {horizontal_symmetry_diff:.2f} > "
                    f"symmetry_tol {symmetry_tol:.2f}"
                ),
            }
        )

    # 3. UIB001 / UIB003: Vertical edge closure parity (opaque coverage >= 90% on top & bottom)
    for edge_name in ("top", "bottom"):
        cov = edge_opaque_coverage[edge_name]
        if cov < MIN_VERTICAL_OPAQUE_COVERAGE:
            failures.append(
                {
                    "gate": "UIB003",
                    "message": (
                        f"{edge_name} edge opaque coverage {cov * 100:.1f}% < "
                        f"{MIN_VERTICAL_OPAQUE_COVERAGE * 100:.0f}% (open or clipped border)"
                    ),
                }
            )

    # 4. UIB005: Margin bounds when provided
    margin_check: dict[str, Any] | None = None
    if margins is not None:
        left_m, top_m, right_m, bottom_m = margins
        horiz_ok = (left_m + right_m) < width
        vert_ok = (top_m + bottom_m) < height
        margin_check = {
            "margins": {"left": left_m, "top": top_m, "right": right_m, "bottom": bottom_m},
            "horizontal_sum": left_m + right_m,
            "vertical_sum": top_m + bottom_m,
            "passed": horiz_ok and vert_ok,
        }
        if not horiz_ok:
            failures.append(
                {
                    "gate": "UIB005",
                    "message": (
                        f"Horizontal margins L+R ({left_m}+{right_m}={left_m + right_m}) "
                        f">= texture width ({width})"
                    ),
                }
            )
        if not vert_ok:
            failures.append(
                {
                    "gate": "UIB005",
                    "message": (
                        f"Vertical margins T+B ({top_m}+{bottom_m}={top_m + bottom_m}) "
                        f">= texture height ({height})"
                    ),
                }
            )

    metrics: dict[str, Any] = {
        "edge_deltas": edge_deltas,
        "edge_opaque_coverage": edge_opaque_coverage,
        "horizontal_symmetry_diff": horizontal_symmetry_diff,
    }
    if margin_check is not None:
        metrics["margin_bounds"] = margin_check

    return {
        "path": str(path),
        "width": width,
        "height": height,
        "passed": len(failures) == 0,
        "metrics": metrics,
        "failures": failures,
    }


def collect_pngs(target: Path) -> list[Path]:
    if not target.exists():
        raise FileNotFoundError(f"Target path does not exist: {target}")
    if target.is_file():
        return [target]
    return sorted(p for p in target.rglob("*.png") if p.is_file())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit 9-slice UI chrome PNGs for UIB001/UIB003/UIB005 border & margin gates."
    )
    parser.add_argument("target", type=Path, help="Single PNG file or directory of PNG files")
    parser.add_argument(
        "--bg-rgb",
        type=parse_rgb,
        default=(21, 23, 28),
        help="Background surface RGB as R,G,B (default: 21,23,28)",
    )
    parser.add_argument(
        "--symmetry-tol",
        type=float,
        default=8.0,
        help="Max allowed mean channel diff between left and right outer 2px edges (default: 8)",
    )
    parser.add_argument(
        "--min-edge-delta",
        type=float,
        default=8.0,
        help="Min required mean Euclidean RGB distance from --bg-rgb per edge (default: 8.0)",
    )
    parser.add_argument(
        "--margins",
        type=parse_margins,
        default=None,
        help="Optional 9-slice texture margins as L,T,R,B for UIB005 bounds validation",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report to stdout",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        pngs = collect_pngs(args.target)
    except FileNotFoundError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not pngs:
        msg = f"No PNG files found under: {args.target}"
        if args.json:
            print(json.dumps({"ok": False, "error": msg}, indent=2))
        else:
            print(f"ERROR: {msg}", file=sys.stderr)
        return 1

    results = [
        audit_png(
            png,
            bg_rgb=args.bg_rgb,
            symmetry_tol=args.symmetry_tol,
            min_edge_delta=args.min_edge_delta,
            margins=args.margins,
        )
        for png in pngs
    ]

    passed_count = sum(1 for r in results if r["passed"])
    failed_count = len(results) - passed_count
    all_ok = failed_count == 0

    report = {
        "ok": all_ok,
        "bg_rgb": list(args.bg_rgb),
        "thresholds": {
            "symmetry_tol": args.symmetry_tol,
            "min_edge_delta": args.min_edge_delta,
            "min_vertical_opaque_coverage": MIN_VERTICAL_OPAQUE_COVERAGE,
        },
        "margins": list(args.margins) if args.margins is not None else None,
        "summary": {
            "total": len(results),
            "passed": passed_count,
            "failed": failed_count,
        },
        "results": results,
    }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for res in results:
            status = "PASS" if res["passed"] else "FAIL"
            m = res["metrics"]
            deltas = m.get("edge_deltas", {})
            cov = m.get("edge_opaque_coverage", {})
            sym = m.get("horizontal_symmetry_diff", "-")
            print(
                f"[{status}] {res['path']} ({res['width']}x{res['height']}) "
                f"deltas(T/B/L/R)={deltas.get('top','-')}/{deltas.get('bottom','-')}/"
                f"{deltas.get('left','-')}/{deltas.get('right','-')} "
                f"sym={sym} "
                f"cov(T/B)={cov.get('top','-')}/{cov.get('bottom','-')}"
            )
            for failure in res["failures"]:
                print(f"  - [{failure['gate']}] {failure['message']}")
        print(f"Summary: {passed_count}/{len(results)} passed, {failed_count} failed.")

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
