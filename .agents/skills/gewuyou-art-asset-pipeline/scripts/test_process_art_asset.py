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

    def test_splice_row_upgrades_walk_to_8_frames_and_preserves_other_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_raw = root / "base_raw.png"
            img = Image.new("RGB", (400, 400), (0, 255, 0))
            draw = ImageDraw.Draw(img)
            for r in range(4):
                for c in range(4):
                    cx, cy = 50 + c * 100, 50 + r * 100
                    color = (220, 40, 40) if r == 0 else ((40, 220, 240) if r == 2 else (32, 42, 54))
                    draw.rectangle([cx - 10, cy - 28, cx + 10, cy + 28], fill=color)
            img.save(base_raw)

            base_png = root / "unit.png"
            base_meta = root / "unit.sheet.json"
            paa.process_spritesheet(base_raw, base_png, base_meta, target_standing_height=100, anchor_mode="foot")

            # Create a 4x2 (8-frame) alternating walk strip
            strip_raw = root / "walk_8_raw.png"
            strip = Image.new("RGB", (400, 200), (0, 255, 0))
            sdraw = ImageDraw.Draw(strip)
            for idx in range(8):
                sr, sc = idx // 4, idx % 4
                cx, cy = 50 + sc * 100, 50 + sr * 100
                # Torso
                sdraw.rectangle([cx - 8, cy - 28, cx + 8, cy + 6], fill=(32, 42, 54))
                # Alternating wide / down / passing / push legs across 8 frames
                if idx in (0, 4):  # wide contact
                    sdraw.polygon([(cx - 4, cy + 6), (cx - 22, cy + 28), (cx - 12, cy + 28), (cx + 2, cy + 12)], fill=(32, 42, 54))
                    sdraw.polygon([(cx + 2, cy + 6), (cx + 22, cy + 28), (cx + 12, cy + 28), (cx - 2, cy + 12)], fill=(45, 58, 72))
                elif idx in (1, 5):  # down weight transfer
                    sdraw.polygon([(cx - 4, cy + 6), (cx - 14, cy + 28), (cx - 6, cy + 28), (cx + 2, cy + 12)], fill=(32, 42, 54))
                    sdraw.polygon([(cx + 2, cy + 6), (cx + 14, cy + 26), (cx + 6, cy + 26), (cx - 2, cy + 12)], fill=(45, 58, 72))
                elif idx in (2, 6):  # narrow passing
                    sdraw.rectangle([cx - 5, cy + 6, cx + 5, cy + 28], fill=(32, 42, 54))
                else:  # push off medium stride
                    sdraw.polygon([(cx - 4, cy + 6), (cx - 15, cy + 28), (cx - 7, cy + 28), (cx + 2, cy + 12)], fill=(32, 42, 54))
                    sdraw.polygon([(cx + 2, cy + 6), (cx + 15, cy + 28), (cx + 7, cy + 28), (cx - 2, cy + 12)], fill=(45, 58, 72))
            strip.save(strip_raw)

            out_png = root / "unit_spliced.png"
            out_meta = root / "unit_spliced.sheet.json"
            spliced, meta = paa.splice_spritesheet_row(
                base_png, base_meta, strip_raw, out_png, out_meta, row_index=1, strip_cols=4, strip_rows=2
            )
            self.assertEqual(meta["cols"], 8)
            self.assertEqual(meta["rows"], 4)
            self.assertEqual(meta["row_frames"], [4, 8, 4, 4])
            self.assertEqual(paa.row_frame_count(meta, 0), 4)
            self.assertEqual(paa.row_frame_count(meta, 1), 8)
            self.assertEqual(spliced.size, (meta["cell_width"] * 8, meta["cell_height"] * 4))

            # Verify trailing unused cell in row 0 col 5 is transparent
            cw, ch = meta["cell_width"], meta["cell_height"]
            self.assertEqual(spliced.crop((5 * cw, 0, 6 * cw, ch)).getchannel("A").getbbox(), None)
            # Verify idle row pixel color preserved
            idle_cell = spliced.crop((0, 0, cw, ch))
            px = idle_cell.getpixel((cw // 2, ch // 2))
            self.assertGreater(px[0], 150)

            gait = paa.measure_walk_gait(spliced, meta, row_idx=1)
            self.assertTrue(gait["passed"], msg=str(gait))

    def test_splice_row_attack_preserves_character_height_with_tall_weapon(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_raw = root / "base_raw.png"
            img = Image.new("RGB", (400, 400), (0, 255, 0))
            draw = ImageDraw.Draw(img)
            for r in range(4):
                for c in range(4):
                    cx, cy = 50 + c * 100, 50 + r * 100
                    # Standing body height = 56px (scaled to target=100px)
                    draw.rectangle([cx - 10, cy - 28, cx + 10, cy + 28], fill=(32, 42, 54))
            img.save(base_raw)

            base_png = root / "unit.png"
            base_meta = root / "unit.sheet.json"
            paa.process_spritesheet(base_raw, base_png, base_meta, target_standing_height=100, anchor_mode="foot")

            # Attack strip (3x2 = 6 frames): body height matches 56px, PLUS a 22px tall overhead weapon spike
            atk_raw = root / "atk_6_raw.png"
            atk = Image.new("RGB", (300, 200), (0, 255, 0))
            adraw = ImageDraw.Draw(atk)
            for idx in range(6):
                sr, sc = idx // 3, idx % 3
                cx, cy = 50 + sc * 100, 60 + sr * 100
                adraw.rectangle([cx - 10, cy - 28, cx + 10, cy + 28], fill=(32, 42, 54))
                # Thin raised shock-lance / arc above helmet
                adraw.rectangle([cx + 4, cy - 48, cx + 7, cy - 20], fill=(0, 240, 255))
            atk.save(atk_raw)

            out_png = root / "unit_atk.png"
            out_meta = root / "unit_atk.sheet.json"
            spliced, meta = paa.splice_spritesheet_row(
                base_png, base_meta, atk_raw, out_png, out_meta, row_index=2, strip_cols=3, strip_rows=2
            )
            self.assertEqual(meta["row_frames"], [4, 4, 6, 4])
            # Core body height in attack row should remain close to target_standing_height=100 rather than shrinking to ~72
            cw, ch = meta["cell_width"], meta["cell_height"]
            atk_cell = spliced.crop((0, 2 * ch, cw, 3 * ch))
            core_h = paa._estimate_core_body_height(atk_cell)
            self.assertGreaterEqual(core_h, 85)

    def test_measure_walk_gait_rejects_sliding_and_respects_gif_overview(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Construct a sliding walk sheet where torso is centered but all 4 walk frames have frozen legs
            raw_path = root / "slide_raw.png"
            img = Image.new("RGB", (400, 400), (0, 255, 0))
            draw = ImageDraw.Draw(img)
            for r in range(4):
                for c in range(4):
                    cx, cy = 50 + c * 100, 50 + r * 100
                    draw.rectangle([cx - 12, cy - 28, cx + 12, cy + 28], fill=(32, 42, 54))
                    draw.rectangle([cx - 18, cy + 8, cx + 18, cy + 28], fill=(32, 42, 54))
            img.save(raw_path)

            out_png = root / "slide.png"
            out_meta = root / "slide.sheet.json"
            sheet, meta = paa.process_spritesheet(raw_path, out_png, out_meta, target_standing_height=100)
            gait = paa.measure_walk_gait(sheet, meta, row_idx=1)
            self.assertFalse(gait["passed"])
            self.assertGreater(len(gait["failures"]), 0)

            # Verify gif & overview work cleanly with variable row_frames
            meta["cols"] = 6
            meta["row_frames"] = [4, 6, 4, 4]
            wide = Image.new("RGBA", (meta["cell_width"] * 6, meta["cell_height"] * 4), (0, 0, 0, 0))
            wide.paste(sheet, (0, 0))
            gif_out = root / "preview.gif"
            ov_out = root / "overview.png"
            paa.export_sheet_gif(wide, meta, gif_out)
            paa.build_sheets_overview([("test", wide, meta)], ov_out)
            self.assertTrue(gif_out.is_file())
            self.assertTrue(ov_out.is_file())

    def test_measure_walk_gait_rejects_head_bob_and_leg_strobing_and_exports_scroll_gif(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cw, ch = 120, 120
            meta = {"cols": 8, "rows": 4, "cell_width": cw, "cell_height": ch, "row_frames": [4, 8, 4, 4]}

            def build_walk_sheet(head_offsets: list[int], front_bright: list[bool]) -> Image.Image:
                sheet = Image.new("RGBA", (cw * 8, ch * 4), (0, 0, 0, 0))
                draw = ImageDraw.Draw(sheet)
                for c in range(8):
                    cx = c * cw + cw // 2
                    top_y = 14 + head_offsets[c]
                    y_bot = ch + 112
                    # Torso
                    draw.rectangle([cx - 8, ch + top_y, cx + 8, ch + 72], fill=(50, 62, 76, 255))
                    # Legs: wide on 0,4; mid on 1,3,5,7; narrow on 2,6
                    if c in (2, 6):
                        draw.rectangle([cx - 5, ch + 72, cx + 5, y_bot], fill=(60, 72, 86, 255))
                    else:
                        reach = 30 if c in (0, 4) else 18
                        f_col = (150, 175, 195, 255) if front_bright[c] else (30, 38, 48, 255)
                        b_col = (30, 38, 48, 255) if front_bright[c] else (150, 175, 195, 255)
                        draw.polygon(
                            [(cx - 3, ch + 72), (cx - reach, y_bot), (cx - reach + 9, y_bot), (cx + 2, ch + 78)],
                            fill=b_col,
                        )
                        draw.polygon(
                            [(cx + 3, ch + 72), (cx + reach, y_bot), (cx + reach - 9, y_bot), (cx - 2, ch + 78)],
                            fill=f_col,
                        )
                return sheet

            # Valid: gentle 4px head bob, clean 2-step near/far leg polarity swap (flips == 2)
            clean_sheet = build_walk_sheet([2, 4, 0, 2, 2, 4, 0, 2], [True, True, True, True, False, False, False, False])
            clean_res = paa.measure_walk_gait(clean_sheet, meta, row_idx=1)
            self.assertTrue(clean_res["passed"], msg=str(clean_res))
            self.assertEqual(clean_res["leg_lum_sign_flips"], 2)
            self.assertLessEqual(clean_res["head_bob_range_px"], 4)

            scroll_gif = root / "walk_scroll.gif"
            paa.export_walk_scroll_gif(clean_sheet, meta, scroll_gif, fps=9.0, render_height=64)
            self.assertTrue(scroll_gif.is_file())
            self.assertGreater(scroll_gif.stat().st_size, 500)

            # Invalid: 18px head jump + strobing leg luminance every frame (flips == 6)
            bad_sheet = build_walk_sheet([0, 18, 0, 14, 2, 16, 0, 12], [True, False, True, True, False, True, False, True])
            bad_res = paa.measure_walk_gait(bad_sheet, meta, row_idx=1)
            self.assertFalse(bad_res["passed"])
            self.assertTrue(any("head_bob_range_px" in f for f in bad_res["failures"]), msg=str(bad_res))
            self.assertTrue(any("leg_lum_sign_flips" in f for f in bad_res["failures"]), msg=str(bad_res))


if __name__ == "__main__":
    unittest.main()
