#!/usr/bin/env python3
"""Unit tests for audit_ui_chrome.py (UIB001 / UIB003 / UIB005)."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image

import audit_ui_chrome


def _make_bevel_plate(
    width: int = 64,
    height: int = 48,
    *,
    fill: tuple[int, int, int, int] = (34, 38, 48, 255),
    top_border: tuple[int, int, int, int] = (148, 138, 118, 255),
    bottom_border: tuple[int, int, int, int] = (54, 60, 74, 255),
    left_border: tuple[int, int, int, int] = (92, 96, 108, 255),
    right_border: tuple[int, int, int, int] = (92, 96, 108, 255),
    border_px: int = 2,
) -> Image.Image:
    """Create a deterministic top-lit bevel 9-slice plate in 0..w-1 / 0..h-1 coordinates."""
    img = Image.new("RGBA", (width, height), fill)
    px = img.load()
    for y in range(height):
        for x in range(border_px):
            px[x, y] = left_border
            px[width - 1 - x, y] = right_border
    for x in range(width):
        for y in range(border_px):
            px[x, y] = top_border
            px[x, height - 1 - y] = bottom_border
    return img


class TestAuditUiChrome(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmpdir.name)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _save(self, name: str, img: Image.Image) -> Path:
        out = self.tmp / name
        img.save(out, format="PNG")
        return out

    def test_valid_symmetric_top_lit_bevel_passes(self) -> None:
        """A symmetric top-lit bevel plate with directional top/bottom luma passes all gates."""
        path = self._save("valid_plate.png", _make_bevel_plate(64, 48))
        result = audit_ui_chrome.audit_png(
            path,
            bg_rgb=(21, 23, 28),
            symmetry_tol=8.0,
            min_edge_delta=8.0,
            margins=(12, 12, 12, 12),
        )
        self.assertTrue(result["passed"], msg=f"Unexpected failures: {result['failures']}")
        self.assertEqual(result["metrics"]["horizontal_symmetry_diff"], 0.0)
        self.assertGreaterEqual(result["metrics"]["edge_deltas"]["top"], 100.0)
        self.assertGreaterEqual(result["metrics"]["edge_deltas"]["bottom"], 40.0)
        self.assertEqual(result["metrics"]["edge_opaque_coverage"]["top"], 1.0)
        self.assertEqual(result["metrics"]["edge_opaque_coverage"]["bottom"], 1.0)

        # Also verify CLI exit code 0 and JSON output
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = audit_ui_chrome.main([str(path), "--margins", "12,12,12,12", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["summary"]["passed"], 1)

    def test_vanished_pitch_black_top_edge_fails_visibility(self) -> None:
        """A top edge blending into the dark background fails 4-edge visibility (UIB001)."""
        path = self._save(
            "vanished_top.png",
            _make_bevel_plate(64, 48, top_border=(20, 22, 27, 255)),
        )
        result = audit_ui_chrome.audit_png(
            path,
            bg_rgb=(21, 23, 28),
            symmetry_tol=8.0,
            min_edge_delta=8.0,
        )
        self.assertFalse(result["passed"])
        self.assertLess(result["metrics"]["edge_deltas"]["top"], 8.0)
        self.assertTrue(
            any(f["gate"] == "UIB001" and "top edge" in f["message"] for f in result["failures"]),
            msg=f"Expected UIB001 top-edge failure, got: {result['failures']}",
        )

    def test_asymmetric_clipped_right_border_fails_symmetry_and_visibility(self) -> None:
        """A missing/transparent right border fails both horizontal symmetry and visibility."""
        path = self._save(
            "clipped_right.png",
            _make_bevel_plate(64, 48, right_border=(0, 0, 0, 0)),
        )
        result = audit_ui_chrome.audit_png(
            path,
            bg_rgb=(21, 23, 28),
            symmetry_tol=8.0,
            min_edge_delta=8.0,
        )
        self.assertFalse(result["passed"])
        self.assertGreater(result["metrics"]["horizontal_symmetry_diff"], 8.0)
        self.assertLess(result["metrics"]["edge_deltas"]["right"], 8.0)
        messages = [f["message"] for f in result["failures"]]
        self.assertTrue(any("right edge" in m for m in messages))
        self.assertTrue(any("symmetry" in m.lower() for m in messages))

    def test_open_transparent_bottom_edge_fails_vertical_closure(self) -> None:
        """An open/transparent bottom border fails vertical opaque coverage closure (UIB003)."""
        path = self._save(
            "open_bottom.png",
            _make_bevel_plate(64, 48, bottom_border=(0, 0, 0, 0)),
        )
        result = audit_ui_chrome.audit_png(path, bg_rgb=(21, 23, 28))
        self.assertFalse(result["passed"])
        self.assertTrue(
            any(f["gate"] == "UIB003" and "bottom edge" in f["message"] for f in result["failures"]),
            msg=f"Expected UIB003 bottom closure failure, got: {result['failures']}",
        )

    def test_margin_overflow_fails_bounds_check(self) -> None:
        """Margins where L + R >= width fail UIB005 bounds validation."""
        path = self._save("small_plate.png", _make_bevel_plate(32, 32))
        result = audit_ui_chrome.audit_png(
            path,
            bg_rgb=(21, 23, 28),
            margins=(16, 8, 16, 8),
        )
        self.assertFalse(result["passed"])
        self.assertTrue(
            any(f["gate"] == "UIB005" and "Horizontal margins" in f["message"] for f in result["failures"]),
            msg=f"Expected UIB005 horizontal margin failure, got: {result['failures']}",
        )

        # CLI returns exit code 1 on failure
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = audit_ui_chrome.main([str(path), "--margins", "16,8,16,8", "--json"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["summary"]["failed"], 1)


if __name__ == "__main__":
    unittest.main()
