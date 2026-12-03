#!/usr/bin/env python3
"""Unit tests for the product-neutral green-screen 2D asset post-processor."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import process_art_asset as paa  # noqa: E402


class ProcessArtAssetTests(unittest.TestCase):
    def test_chroma_key_preserves_cyan_glow_and_clears_green_screen(self) -> None:
        img = Image.new("RGB", (60, 60), (0, 255, 0))
        draw = ImageDraw.Draw(img)
        draw.rectangle([15, 15, 35, 35], fill=(28, 36, 48))
        draw.rectangle([20, 20, 30, 30], fill=(0, 240, 255))

        rgba = paa.chroma_key_and_despill(img)
        self.assertEqual(rgba.getpixel((2, 2))[3], 0)
        self.assertEqual(rgba.getpixel((20, 20))[3], 255)
        self.assertEqual(rgba.getpixel((25, 25))[3], 255)
        self.assertGreater(rgba.getpixel((25, 25))[2], 230)

    def test_process_ui_frame_symmetrizes_four_quadrants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_path = root / "panel_raw.png"
            out_path = root / "panel_out.png"

            img = Image.new("RGB", (120, 120), (0, 255, 0))
            draw = ImageDraw.Draw(img)
            draw.rectangle([12, 12, 107, 107], fill=(20, 28, 38), outline=(0, 240, 255), width=4)
            # Deliberately asymmetric bright pixel in top-right corner should be replaced by TL mirror
            img.putpixel((95, 20), (255, 80, 80))
            img.save(raw_path)

            result = paa.process_ui_frame(raw_path, out_path, size=68, symmetrize=True)
            self.assertEqual(result.size, (68, 68))
            self.assertEqual(result.getpixel((6, 6)), result.getpixel((61, 6)))
            self.assertEqual(result.getpixel((6, 6)), result.getpixel((6, 61)))
            self.assertEqual(result.getpixel((6, 6)), result.getpixel((61, 61)))

    def test_process_spritesheet_foot_and_center_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_path = root / "sheet_raw.png"
            img = Image.new("RGB", (400, 400), (0, 255, 0))
            draw = ImageDraw.Draw(img)

            for r in range(4):
                for c in range(4):
                    cx = 50 + c * 100
                    cy = 50 + r * 100
                    if r < 3:
                        draw.rectangle([cx - 12, cy - 28, cx + 12, cy + 28], fill=(32, 42, 54))
                        draw.rectangle([cx + 4, cy - 18, cx + 16, cy - 12], fill=(0, 240, 255))
                    else:
                        # Wide, shorter wreckage silhouette in row 3
                        draw.rectangle([cx - 26, cy + 8, cx + 26, cy + 26], fill=(32, 42, 54))
            img.save(raw_path)

            out_foot = root / "unit_foot.png"
            meta_foot = root / "unit_foot.sheet.json"
            sheet_foot, meta_dict = paa.process_spritesheet(
                raw_path, out_foot, meta_foot, target_standing_height=100, anchor_mode="foot"
            )
            self.assertTrue(out_foot.is_file())
            self.assertTrue(meta_foot.is_file())
            parsed = json.loads(meta_foot.read_text(encoding="utf-8"))
            self.assertEqual(parsed["cols"], 4)
            self.assertEqual(parsed["rows"], 4)
            self.assertGreater(parsed["bottom_pad_ratio"], 0.0)
            self.assertAlmostEqual(parsed["standing_height_ratio"], meta_dict["standing_height_ratio"])
            self.assertEqual(sheet_foot.size, (parsed["cell_width"] * 4, parsed["cell_height"] * 4))

            out_center = root / "unit_center.png"
            meta_center = root / "unit_center.sheet.json"
            _, center_dict = paa.process_spritesheet(
                raw_path, out_center, meta_center, target_standing_height=100, anchor_mode="center"
            )
            self.assertEqual(center_dict["bottom_pad_ratio"], 0.0)
            self.assertEqual(center_dict["anchor_mode"], "center")

    def test_magenta_chroma_key_preserves_green_subject(self) -> None:
        img = Image.new("RGB", (50, 50), (255, 0, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle([15, 15, 35, 35], fill=(0, 224, 85))

        rgba = paa.chroma_key_and_despill(img, key_color="magenta")
        self.assertEqual(rgba.getpixel((2, 2))[3], 0)
        self.assertEqual(rgba.getpixel((25, 25)), (0, 224, 85, 255))

    def test_alpha_bleed_fills_transparent_border_rgb_without_raising_alpha(self) -> None:
        img = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        img.putpixel((5, 5), (200, 100, 50, 255))

        bled = paa.alpha_bleed(img, iterations=1)
        self.assertEqual(bled.getpixel((5, 5)), (200, 100, 50, 255))
        self.assertEqual(bled.getpixel((4, 5)), (200, 100, 50, 0))
        self.assertEqual(bled.getpixel((0, 0)), (0, 0, 0, 0))

    def test_torso_centroid_alignment_eliminates_stride_jitter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_path = root / "walk_stride_raw.png"
            img = Image.new("RGB", (400, 400), (0, 255, 0))
            draw = ImageDraw.Draw(img)

            for r in range(4):
                for c in range(4):
                    cx = 50 + c * 100
                    cy = 50 + r * 100
                    if r < 3:
                        # Centered torso across all frames, asymmetric leg swing in row 1
                        draw.rectangle([cx - 8, cy - 26, cx + 8, cy + 6], fill=(32, 42, 54))
                        draw.rectangle([cx + 2, cy - 22, cx + 8, cy - 16], fill=(0, 240, 255))
                        if r == 1 and c == 0:
                            draw.rectangle([cx - 24, cy + 6, cx + 6, cy + 28], fill=(32, 42, 54))
                        elif r == 1 and c == 2:
                            draw.rectangle([cx - 4, cy + 6, cx + 26, cy + 28], fill=(32, 42, 54))
                        else:
                            draw.rectangle([cx - 6, cy + 6, cx + 6, cy + 28], fill=(32, 42, 54))
                    else:
                        draw.rectangle([cx - 24, cy + 10, cx + 24, cy + 28], fill=(32, 42, 54))
            img.save(raw_path)

            out_png = root / "unit_torso_aligned.png"
            out_meta = root / "unit_torso_aligned.sheet.json"
            sheet, meta = paa.process_spritesheet(
                raw_path, out_png, out_meta, target_standing_height=100, anchor_mode="foot"
            )
            jitter = paa.measure_row_torso_jitter(sheet, meta, row_idx=1)
            self.assertLessEqual(jitter, 1.5)


if __name__ == "__main__":
    unittest.main()
