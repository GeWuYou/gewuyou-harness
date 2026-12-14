#!/usr/bin/env python3
"""Unit tests for gewuyou-audio-asset-pipeline."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audio_pipeline as ap


class AudioPipelineTests(unittest.TestCase):
    def _sample_recipes(self) -> dict:
        return {
            "sampleRate": 24000,
            "peakCeilingDb": -1.0,
            "highpassHz": 40.0,
            "lowpassHz": 8000.0,
            "cues": [
                {
                    "id": "BrassClick",
                    "category": "ui",
                    "durationMs": 90,
                    "variants": 2,
                    "seed": 42,
                    "layers": [
                        {
                            "type": "modal",
                            "gain": 0.7,
                            "partials": [
                                {"freq": 1200, "gain": 1.0, "decayMs": 28, "dropHz": 80},
                                {"freq": 2340, "gain": 0.4, "decayMs": 16},
                            ],
                        },
                        {
                            "type": "noise",
                            "color": "white",
                            "durationMs": 15,
                            "gain": 0.2,
                            "filter": {"type": "bandpass", "freq": 2600, "q": 1.5},
                            "env": {"attackMs": 1.0, "decayMs": 10},
                        },
                    ],
                },
                {
                    "id": "PlasmaImpact",
                    "category": "impact",
                    "durationMs": 220,
                    "variants": 3,
                    "seed": 108,
                    "layers": [
                        {
                            "type": "fm",
                            "carrierHz": 320,
                            "carrierEndHz": 95,
                            "modHz": 640,
                            "modIndex": 3.5,
                            "modDecayMs": 80,
                            "gain": 0.6,
                            "env": {"attackMs": 2, "decayMs": 95},
                        },
                        {
                            "type": "pluck",
                            "freq": 180,
                            "damping": 0.96,
                            "durationMs": 140,
                            "gain": 0.4,
                        },
                        {
                            "type": "osc",
                            "waveform": "saw",
                            "freqStart": 140,
                            "freqEnd": 48,
                            "curve": "exp",
                            "durationMs": 160,
                            "gain": 0.5,
                            "filter": {"type": "lowpass", "freq": 900, "q": 0.8},
                            "env": {"attackMs": 2, "decayMs": 80},
                        },
                    ],
                },
                {
                    "id": "CavernWind",
                    "category": "ambient",
                    "durationMs": 600,
                    "variants": 1,
                    "loop": True,
                    "seed": 77,
                    "layers": [
                        {
                            "type": "noise",
                            "color": "pink",
                            "gain": 0.7,
                            "flutterMs": 45,
                            "filter": {"type": "bandpass", "freq": 380, "q": 0.9},
                        }
                    ],
                },
            ],
        }

    def test_render_audit_and_audition_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipes = root / "recipes.json"
            out_dir = root / "sfx"
            manifest_path = root / "audio_manifest.json"
            sha_path = root / "outputs.sha256"
            audition_path = root / "audition.html"
            recipes.write_text(json.dumps(self._sample_recipes()), encoding="utf-8")

            manifest = ap.render_recipes(
                recipes,
                out_dir,
                manifest_path=manifest_path,
                res_prefix="res://assets/audio/sfx",
                sha256_path=sha_path,
            )
            self.assertEqual(manifest["schemaVersion"], 1)
            self.assertEqual(len(manifest["cues"]), 3)
            self.assertEqual(len(manifest["cues"][1]["variants"]), 3)
            self.assertTrue((out_dir / "PlasmaImpact_3.wav").is_file())
            self.assertTrue(sha_path.is_file())

            # Determinism check
            first_bytes = (out_dir / "BrassClick.wav").read_bytes()
            ap.render_recipes(recipes, out_dir, manifest_path=manifest_path)
            self.assertEqual(first_bytes, (out_dir / "BrassClick.wav").read_bytes())

            # Audit passes clean
            metrics = ap.audit_audio(out_dir, manifest_path=manifest_path)
            self.assertEqual(len(metrics), 6)
            for m in metrics:
                self.assertEqual(m.issues, [], f"Unexpected audit issues for {m.file}: {m.issues}")

            # Audition HTML contains embedded data URIs and cue IDs
            ap.build_audition_html(out_dir, manifest_path, audition_path)
            html_text = audition_path.read_text(encoding="utf-8")
            self.assertIn("BrassClick", html_text)
            self.assertIn("data:audio/wav;base64,", html_text)
            self.assertIn("Loop Seam", html_text)

    def test_audit_catches_click_clipping_and_silence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Silence
            ap._write_wav(root / "silent.wav", [0.0] * 1200, 24000)
            # Hard click + clipping
            click_clip = [0.99] * 1200
            ap._write_wav(root / "click.wav", click_clip, 24000)
            # Valid smooth sine
            valid = [0.1 * math.sin(2.0 * math.pi * 440.0 * i / 24000) * math.sin(math.pi * i / 2399) for i in range(2400)]
            ap._write_wav(root / "clean.wav", valid, 24000)

            metrics = {m.file: m for m in ap.audit_audio(root)}
            self.assertTrue(any("silent" in x for x in metrics["silent.wav"].issues))
            self.assertTrue(any("peak exceeds ceiling" in x for x in metrics["click.wav"].issues))
            self.assertTrue(any("start click" in x for x in metrics["click.wav"].issues))
            self.assertEqual(metrics["clean.wav"].issues, [])


if __name__ == "__main__":
    unittest.main()
