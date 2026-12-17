#!/usr/bin/env python3
"""Pure stdlib unit tests for audit_trailer.py (zero external media tools required)."""
from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import audit_trailer as auditor  # noqa: E402


def _make_ffprobe_stdout(
    *,
    width: int = 1920,
    height: int = 1080,
    fps: str = "60/1",
    duration: str = "72.000",
    v_codec: str = "h264",
    pix_fmt: str = "yuv420p",
    a_codec: str = "aac",
    sample_rate: str = "48000",
    channels: int = 2,
    include_audio: bool = True,
) -> str:
    streams = [
        {
            "codec_type": "video",
            "codec_name": v_codec,
            "pix_fmt": pix_fmt,
            "width": width,
            "height": height,
            "r_frame_rate": fps,
        }
    ]
    if include_audio:
        streams.append({
            "codec_type": "audio",
            "codec_name": a_codec,
            "sample_rate": sample_rate,
            "channels": channels,
        })
    return json.dumps({"streams": streams, "format": {"duration": duration}})


def _make_vol_stderr(mean_db: float = -18.5, max_db: float = -0.6) -> str:
    return (
        "[Parsed_volumedetect_0 @ 0x1] n_samples: 6912000\n"
        f"[Parsed_volumedetect_0 @ 0x1] mean_volume: {mean_db:.1f} dB\n"
        f"[Parsed_volumedetect_0 @ 0x1] max_volume: {max_db:.1f} dB\n"
    )


class AuditTrailerTests(unittest.TestCase):
    def test_evaluate_deliverable_passes_valid_master(self) -> None:
        probed = {
            "path": "master.mp4",
            "size_bytes": 52 * 1024 * 1024,
            "size_mb": 52.0,
            "duration_sec": 72.0,
            "video": {"codec": "h264", "pix_fmt": "yuv420p", "width": 1920, "height": 1080, "fps": 60.0},
            "audio": {"codec": "aac", "sample_rate": 48000, "channels": 2, "mean_volume_db": -19.0, "max_volume_db": -0.4},
        }
        findings = auditor.evaluate_deliverable(
            "landscape_zh",
            probed,
            expected_width=1920,
            expected_height=1080,
            expected_fps=60.0,
            expected_duration=72.0,
        )
        self.assertEqual(findings, [])

    def test_evaluate_deliverable_flags_trl001_through_trl004(self) -> None:
        bad = {
            "path": "bad.mp4",
            "size_bytes": 25 * 1024 * 1024,
            "size_mb": 25.0,
            "duration_sec": 68.7,
            "video": {"codec": "vp9", "pix_fmt": "yuv444p", "width": 1440, "height": 810, "fps": 25.0},
            "audio": {"codec": "mp3", "sample_rate": 44100, "channels": 1, "mean_volume_db": -42.0, "max_volume_db": 0.0},
        }
        findings = auditor.evaluate_deliverable(
            "wechat_zh",
            bad,
            expected_width=1920,
            expected_height=1080,
            expected_fps=30.0,
            expected_duration=72.0,
            max_mb=20.0,
        )
        gates = {item["gate"] for item in findings}
        self.assertEqual(gates, {"TRL001", "TRL002", "TRL003", "TRL004"})

    def test_audit_manifest_auto_enforces_wechat_20mb_cap_and_resolves_base_dir(self) -> None:
        with tempfile.TemporaryDirectory(prefix="trailer-audit-test-") as td:
            root = Path(td)
            mp4_master = root / "master.mp4"
            mp4_wechat = root / "wechat.mp4"
            mp4_master.write_bytes(b"\x00" * 1024)
            mp4_wechat.write_bytes(b"\x00" * 1024)

            manifest_path = root / "trailer_manifest.json"
            manifest = {
                "schema_version": 1,
                "target_duration_sec": 72.0,
                "deliverables": {
                    "landscape_zh": {"path": "/moved/elsewhere/master.mp4", "width": 1920, "height": 1080, "fps": 60.0},
                    "wechat_zh": {"path": "wechat.mp4", "width": 1920, "height": 1080, "fps": 30.0},
                },
            }
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            def fake_run(cmd, **_kwargs):
                if "ffprobe" in cmd[0]:
                    fps = "30/1" if "wechat.mp4" in cmd[-1] else "60/1"
                    return subprocess.CompletedProcess(cmd, 0, stdout=_make_ffprobe_stdout(fps=fps), stderr="")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr=_make_vol_stderr())

            with patch.object(auditor.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"), \
                 patch.object(auditor.subprocess, "run", side_effect=fake_run):
                probed, findings = auditor.audit_manifest(manifest_path, base_dir=root)
                self.assertEqual(findings, [])
                self.assertEqual(set(probed.keys()), {"landscape_zh", "wechat_zh"})

                # Now simulate oversized wechat file (> 20 MB)
                with patch.object(auditor, "probe_media") as mock_probe:
                    mock_probe.side_effect = [
                        {
                            "path": str(mp4_master), "size_bytes": 50 * 1024 * 1024, "size_mb": 50.0, "duration_sec": 72.0,
                            "video": {"codec": "h264", "pix_fmt": "yuv420p", "width": 1920, "height": 1080, "fps": 60.0},
                            "audio": {"codec": "aac", "sample_rate": 48000, "channels": 2, "mean_volume_db": -19.0, "max_volume_db": -0.5},
                        },
                        {
                            "path": str(mp4_wechat), "size_bytes": 21 * 1024 * 1024, "size_mb": 21.0, "duration_sec": 72.0,
                            "video": {"codec": "h264", "pix_fmt": "yuv420p", "width": 1920, "height": 1080, "fps": 30.0},
                            "audio": {"codec": "aac", "sample_rate": 48000, "channels": 2, "mean_volume_db": -19.0, "max_volume_db": -0.5},
                        },
                    ]
                    _, over_findings = auditor.audit_manifest(manifest_path, base_dir=root)
                    self.assertEqual(len(over_findings), 1)
                    self.assertEqual(over_findings[0]["gate"], "TRL003")
                    self.assertEqual(over_findings[0]["target"], "wechat_zh")

    def test_audit_raw_captures_trl005(self) -> None:
        with tempfile.TemporaryDirectory(prefix="trailer-raw-test-") as td:
            raw_dir = Path(td)
            good_shot = raw_dir / "zh_CN" / "01_intro"
            bad_shot = raw_dir / "zh_CN" / "02_muted"
            good_shot.mkdir(parents=True)
            bad_shot.mkdir(parents=True)

            (good_shot / "shot_meta.json").write_text(json.dumps({
                "shot_id": "01_intro", "locale": "zh_CN",
                "target_frames": 480, "captured_png_count": 485,
                "wav_sample_rate": 48000, "wav_peak": 0.24,
            }), encoding="utf-8")
            (bad_shot / "shot_meta.json").write_text(json.dumps({
                "shot_id": "02_muted", "locale": "zh_CN",
                "target_frames": 720, "captured_png_count": 600,
                "wav_sample_rate": 44100, "wav_peak": 0.0,
            }), encoding="utf-8")

            shots, findings = auditor.audit_raw_captures(raw_dir)
            self.assertEqual(len(shots), 2)
            self.assertEqual(len(findings), 3)
            self.assertTrue(all(f["gate"] == "TRL005" and f["target"] == "zh_CN/02_muted" for f in findings))

    def test_contact_sheet_builds_expected_ffmpeg_tile_command(self) -> None:
        with tempfile.TemporaryDirectory(prefix="trailer-sheet-test-") as td:
            root = Path(td)
            mp4 = root / "portrait.mp4"
            out_png = root / "sheet.png"
            mp4.write_bytes(b"\x00" * 64)
            seen_cmds: list[list[str]] = []

            def fake_run(cmd, **_kwargs):
                seen_cmds.append(cmd)
                if "ffprobe" in cmd[0]:
                    return subprocess.CompletedProcess(
                        cmd, 0, stdout=_make_ffprobe_stdout(width=1080, height=1920, duration="72.0"), stderr=""
                    )
                out_png.write_bytes(b"PNG")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with patch.object(auditor.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"), \
                 patch.object(auditor.subprocess, "run", side_effect=fake_run):
                result = auditor.generate_contact_sheet(mp4, out_png, cols=4, rows=3)
                self.assertEqual(result, out_png)
                self.assertEqual(len(seen_cmds), 2)
                vf_arg = seen_cmds[1][seen_cmds[1].index("-vf") + 1]
                self.assertIn("scale=270:-1:flags=lanczos", vf_arg)
                self.assertIn("tile=4x3", vf_arg)

    def test_missing_ffprobe_returns_exit_2_gracefully(self) -> None:
        with tempfile.TemporaryDirectory(prefix="trailer-missing-tool-") as td:
            mp4 = Path(td) / "clip.mp4"
            mp4.write_bytes(b"\x00" * 16)
            stderr = io.StringIO()
            with patch.object(auditor.shutil, "which", return_value=None), \
                 patch.object(sys, "stderr", stderr):
                rc = auditor.main(["audit", "--file", str(mp4)])
            self.assertEqual(rc, 2)
            self.assertIn("ffprobe", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
