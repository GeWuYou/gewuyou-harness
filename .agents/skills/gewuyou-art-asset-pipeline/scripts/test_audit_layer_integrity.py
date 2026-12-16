#!/usr/bin/env python3
"""Unit tests for the RGBA layer integrity auditor (S1/S2/S3/S5)."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit_layer_integrity as ali  # noqa: E402
import process_art_asset as paa  # noqa: E402


def _make_clean_organic_sprite(size: int = 100) -> Image.Image:
    """Create a smooth elliptical sprite (no straight cuts) in bright colored RGB."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([24, 18, 76, 82], fill=(72, 118, 168, 255))
    draw.ellipse([34, 28, 66, 60], fill=(180, 210, 235, 255))
    return img


class AuditLayerIntegrityTests(unittest.TestCase):
    def test_clean_alpha_bled_sprite_passes_all_gates_including_s5_zero(self) -> None:
        img = paa.alpha_bleed(_make_clean_organic_sprite(), iterations=2)
        res = ali.audit_image(img, check_dark_halo=True)
        self.assertTrue(res["passed"], msg=str(res))
        self.assertEqual(res["s1_black_core_px"], 0)
        self.assertEqual(res["s2_orphan_px"], 0)
        self.assertEqual(res["s3_straight_cut_count"], 0)
        self.assertEqual(res["s5_dark_halo_px"], 0)

    def test_s1_catches_black_core_strip_standalone_and_with_reference(self) -> None:
        master = _make_clean_organic_sprite()
        corrupted = master.copy()
        # Paint a 10px semi-transparent black-core strip (0, 0, 0, 120) directly adjacent to colored art
        for y in range(40, 50):
            corrupted.putpixel((50, y), (0, 0, 0, 120))
        corrupted = paa.alpha_bleed(corrupted, iterations=2)

        standalone = ali.audit_image(corrupted)
        self.assertFalse(standalone["passed"])
        self.assertEqual(standalone["s1_mode"], "standalone")
        self.assertEqual(standalone["s1_black_core_px"], 10)
        self.assertTrue(any("S1" in f for f in standalone["failures"]))

        with_ref = ali.audit_image(corrupted, reference=master)
        self.assertFalse(with_ref["passed"])
        self.assertEqual(with_ref["s1_mode"], "reference")
        self.assertEqual(with_ref["s1_black_core_px"], 10)

        # Verify intentional opaque black outline (alpha=255) does NOT false-positive in standalone mode
        outlined = _make_clean_organic_sprite()
        for y in range(40, 50):
            outlined.putpixel((50, y), (0, 0, 0, 255))
        outlined = paa.alpha_bleed(outlined, iterations=2)
        standalone_ok = ali.audit_image(outlined)
        self.assertTrue(standalone_ok["passed"], msg=str(standalone_ok))
        self.assertEqual(standalone_ok["s1_black_core_px"], 0)

    def test_s2_catches_detached_speck_storm(self) -> None:
        img = paa.alpha_bleed(_make_clean_organic_sprite(120), iterations=2)
        draw = ImageDraw.Draw(img)
        # Add 15 detached 2x2 islands (= 60 orphan pixels > 40 default) away from the main sprite
        for i in range(15):
            sx = 4 + (i % 5) * 6
            sy = 4 + (i // 5) * 6
            draw.rectangle([sx, sy, sx + 1, sy + 1], fill=(150, 180, 210, 255))

        res = ali.audit_image(img)
        self.assertFalse(res["passed"])
        self.assertEqual(res["s2_orphan_components"], 15)
        self.assertEqual(res["s2_orphan_px"], 60)
        self.assertTrue(any("S2" in f for f in res["failures"]))

    def test_s3_catches_interior_straight_cut_and_ignores_canvas_border_crop(self) -> None:
        # 1) Interior 32px vertical straight mask cut at x=50, y=24..55
        cut_img = _make_clean_organic_sprite(100)
        for y in range(24, 56):
            for x in range(51, 100):
                cut_img.putpixel((x, y), (0, 0, 0, 0))
        cut_img = paa.alpha_bleed(cut_img, iterations=2)

        cut_res = ali.audit_image(cut_img)
        self.assertFalse(cut_res["passed"])
        self.assertGreaterEqual(cut_res["s3_straight_cut_count"], 1)
        self.assertGreaterEqual(cut_res["s3_max_straight_cut_px"], 32)
        self.assertTrue(any("S3" in f for f in cut_res["failures"]))

        # 2) Intentional canvas-border crop: large ellipse extending flush to bottom canvas border (y=99)
        border_img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        bdraw = ImageDraw.Draw(border_img)
        bdraw.ellipse([12, 48, 88, 128], fill=(90, 140, 185, 255))
        border_img = paa.alpha_bleed(border_img, iterations=2)

        border_res = ali.audit_image(border_img)
        self.assertTrue(border_res["passed"], msg=str(border_res))
        self.assertEqual(border_res["s3_straight_cut_count"], 0)

    def test_s5_reports_missing_alpha_bleed_and_drops_to_zero_after_bleed(self) -> None:
        raw_sprite = _make_clean_organic_sprite()
        # Without alpha bleed: advisory only by default (passed=True, s5_dark_halo_px > 0)
        adv_res = ali.audit_image(raw_sprite, check_dark_halo=False)
        self.assertTrue(adv_res["passed"], msg=str(adv_res))
        self.assertGreater(adv_res["s5_dark_halo_px"], 0)
        self.assertEqual(len(adv_res["advisories"]), 1)

        # With --check-dark-halo strict flag: fails
        strict_res = ali.audit_image(raw_sprite, check_dark_halo=True)
        self.assertFalse(strict_res["passed"])
        self.assertTrue(any("S5" in f for f in strict_res["failures"]))

        # After process_art_asset.alpha_bleed: drops to 0 and passes strict check
        bled = paa.alpha_bleed(raw_sprite, iterations=2)
        clean_res = ali.audit_image(bled, check_dark_halo=True)
        self.assertTrue(clean_res["passed"], msg=str(clean_res))
        self.assertEqual(clean_res["s5_dark_halo_px"], 0)

    def test_cli_single_file_and_directory_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_path = root / "clean.png"
            bad_path = root / "bad.png"
            ref_path = root / "ref.png"

            master = _make_clean_organic_sprite()
            master.save(ref_path)
            paa.alpha_bleed(master, iterations=2).save(clean_path)

            bad = master.copy()
            for y in range(40, 48):
                bad.putpixel((50, y), (0, 0, 0, 120))
            paa.alpha_bleed(bad, iterations=2).save(bad_path)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_clean = ali.main([str(clean_path), "--json", "--check-dark-halo"])
            self.assertEqual(rc_clean, 0)
            parsed = json.loads(buf.getvalue())
            self.assertTrue(parsed["passed"])
            self.assertEqual(parsed["s5_dark_halo_px"], 0)

            buf_bad = io.StringIO()
            with contextlib.redirect_stdout(buf_bad):
                rc_bad = ali.main([str(bad_path), "--reference", str(ref_path), "--json"])
            self.assertEqual(rc_bad, 1)
            parsed_bad = json.loads(buf_bad.getvalue())
            self.assertFalse(parsed_bad["passed"])
            self.assertEqual(parsed_bad["s1_black_core_px"], 8)

            buf_dir = io.StringIO()
            with contextlib.redirect_stdout(buf_dir):
                rc_dir = ali.main([str(root), "--json"])
            self.assertEqual(rc_dir, 1)
            parsed_dir = json.loads(buf_dir.getvalue())
            self.assertFalse(parsed_dir["passed"])
            self.assertEqual(parsed_dir["file_count"], 3)


if __name__ == "__main__":
    unittest.main()
