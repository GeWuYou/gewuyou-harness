#!/usr/bin/env python3
"""Pure stdlib unit tests for audit_portrait_rig.py."""

from __future__ import annotations

import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import audit_portrait_rig as auditor


def make_valid_rig() -> dict:
    """Build a complete, physically sound multi-layer portrait rig that passes all gates."""
    head_parent_pivot = {
        "x": 0.50,
        "y": 0.36,
        "pendulumDeg": 1.0,
        "periodMult": 1,
        "phaseOffset": 0.0,
    }
    return {
        "canvasWidth": 1024,
        "canvasHeight": 1024,
        "camera": {"enabled": False},
        "layers": [
            {
                "id": "backdrop",
                "kind": "background",
                "role": "background",
                "bounds": [0.0, 0.0, 1.0, 1.0],
                "sway": {"mode": "rigid", "amplitude": 0.0, "periodMult": 1},
                "motion": {"pendulumDeg": 0.0, "periodMult": 1, "phaseOffset": 0.0, "floatEnabled": False},
            },
            {
                "id": "hair_back",
                "kind": "part",
                "role": "hair_back",
                "bounds": [0.22, 0.16, 0.78, 0.88],
                "pin": {
                    "x0": 0.50,
                    "y0": 0.22,
                    "x1": 0.50,
                    "y1": 0.86,
                    "fixedRadius": 0.08,
                    "influenceRadius": 0.62,
                },
                "sway": {
                    "mode": "strand_flow",
                    "amplitude": 0.014,
                    "waveFreq": 1.1,
                    "periodMult": 1,
                    "phaseOffset": 0.0,
                    "directionDeg": 0.0,
                    "irregularity": 0.25,
                    "strandSpread": 1.2,
                },
                "motion": {"pendulumDeg": 0.0, "periodMult": 1, "phaseOffset": 0.0, "floatEnabled": False},
                "occludedBy": ["body", "head"],
                "underlapPx": 24,
            },
            {
                "id": "twintail_left",
                "kind": "part",
                "role": "twintail",
                "bounds": [0.14, 0.20, 0.42, 0.84],
                "pin": {
                    "x0": 0.38,
                    "y0": 0.24,
                    "x1": 0.22,
                    "y1": 0.82,
                    "fixedRadius": 0.05,
                    "influenceRadius": 0.58,
                },
                "sway": {
                    "mode": "spline_flow",
                    "amplitude": 0.014,
                    "waveFreq": 1.5,
                    "periodMult": 2,
                    "phaseOffset": 0.4,
                    "directionDeg": 0.0,
                },
                "motion": {"pendulumDeg": 0.5, "periodMult": 2, "phaseOffset": 0.4, "floatEnabled": False},
                "parentPivot": copy.deepcopy(head_parent_pivot),
            },
            {
                "id": "body",
                "kind": "part",
                "role": "body",
                "bounds": [0.30, 0.36, 0.70, 0.96],
                "pin": {"x0": 0.50, "y0": 0.92, "x1": 0.50, "y1": 0.36, "fixedRadius": 0.0, "influenceRadius": 0.0},
                "sway": {"mode": "rigid", "amplitude": 0.0, "periodMult": 1, "phaseOffset": 0.0},
                "motion": {"pendulumDeg": 0.0, "periodMult": 1, "phaseOffset": 0.0, "floatEnabled": False},
                "chestBounce": {
                    "cx": 0.50,
                    "cy": 0.48,
                    "rx": 0.036,
                    "ry": 0.034,
                    "breathLift": 0.005,
                    "jiggleAmp": 0.0015,
                    "breathSwell": 0.0,
                    "periodMult": 1,
                },
                "occludedBy": ["head"],
                "underlapPx": 18,
            },
            {
                "id": "head",
                "kind": "part",
                "role": "head",
                "bounds": [0.38, 0.14, 0.62, 0.38],
                "pin": {"x0": 0.50, "y0": 0.36, "x1": 0.50, "y1": 0.14, "fixedRadius": 0.0, "influenceRadius": 0.0},
                "sway": {"mode": "rigid", "amplitude": 0.0, "periodMult": 1, "phaseOffset": 0.0},
                "motion": {"pendulumDeg": 1.0, "periodMult": 1, "phaseOffset": 0.0, "floatEnabled": False},
                "occludedBy": ["bang_front"],
                "underlapPx": 36,
            },
            {
                "id": "blink",
                "kind": "blink",
                "role": "blink",
                "bounds": [0.42, 0.22, 0.58, 0.29],
                "pin": {"x0": 0.50, "y0": 0.36, "x1": 0.50, "y1": 0.14, "fixedRadius": 0.0, "influenceRadius": 0.0},
                "sway": {"mode": "rigid", "amplitude": 0.0, "periodMult": 1, "phaseOffset": 0.0},
                "motion": {"pendulumDeg": 1.0, "periodMult": 1, "phaseOffset": 0.0, "floatEnabled": False},
                "blink": {
                    "headLayerId": "head",
                    "eyeEllipses": [
                        {"cx": 0.46, "cy": 0.255, "rx": 0.024, "ry": 0.014},
                        {"cx": 0.54, "cy": 0.255, "rx": 0.024, "ry": 0.014},
                    ],
                    "blinkDurationSec": 0.14,
                },
            },
            {
                "id": "bang_front",
                "kind": "part",
                "role": "bang",
                "bounds": [0.40, 0.16, 0.60, 0.30],
                "pin": {
                    "x0": 0.50,
                    "y0": 0.16,
                    "x1": 0.50,
                    "y1": 0.30,
                    "fixedRadius": 0.03,
                    "influenceRadius": 0.14,
                },
                "sway": {
                    "mode": "linear",
                    "amplitude": 0.010,
                    "waveFreq": 1.0,
                    "periodMult": 2,
                    "phaseOffset": 0.3,
                    "directionDeg": 0.0,
                },
                "motion": {"pendulumDeg": 0.6, "periodMult": 2, "phaseOffset": 0.3, "floatEnabled": False},
                "parentPivot": copy.deepcopy(head_parent_pivot),
            },
            {
                "id": "hair_pin",
                "kind": "part",
                "role": "accessory",
                "bounds": [0.55, 0.18, 0.61, 0.23],
                "pin": {"x0": 0.50, "y0": 0.36, "x1": 0.50, "y1": 0.14, "fixedRadius": 0.0, "influenceRadius": 0.0},
                "sway": {"mode": "rigid", "amplitude": 0.0, "periodMult": 1, "phaseOffset": 0.0},
                "motion": {"pendulumDeg": 1.0, "periodMult": 1, "phaseOffset": 0.0, "floatEnabled": False},
            },
        ],
        "qa": {
            "protectedPoints": [
                {"name": "left_shoulder", "x": 0.36, "y": 0.42},
                {"name": "right_shoulder", "x": 0.64, "y": 0.42},
            ],
            "accessoryPairs": [
                {"accessory": "hair_pin", "host": "head"},
            ],
        },
    }


def _layer(rig: dict, layer_id: str) -> dict:
    for item in rig["layers"]:
        if item["id"] == layer_id:
            return item
    raise KeyError(layer_id)


class AuditPortraitRigTests(unittest.TestCase):
    def test_valid_multi_layer_rig_passes_all_gates(self) -> None:
        rig = make_valid_rig()
        report = auditor.audit_rig(rig, phases=12, grid=12)
        self.assertTrue(report["passed"], report)
        for gate_key in ("A", "B", "C", "F", "U", "S6"):
            self.assertTrue(report["gates"][gate_key]["passed"], f"Gate {gate_key} failed: {report['gates'][gate_key]}")
        self.assertEqual(report["gates"]["G"]["warnings"], [])

    def test_gate_a_catches_spline_flow_flips_and_instability(self) -> None:
        rig = make_valid_rig()
        twintail = _layer(rig, "twintail_left")
        twintail["sway"]["amplitude"] = 0.28
        twintail["sway"]["waveFreq"] = 2.5

        report = auditor.audit_rig(rig, phases=12, grid=12)
        self.assertFalse(report["passed"])
        gate_a = report["gates"]["A"]
        self.assertFalse(gate_a["passed"])
        self.assertGreater(gate_a["metrics"]["twintail_left"]["flips"], 0)
        joined = "\n".join(gate_a["failures"])
        self.assertIn("spline_flow instability", joined)
        self.assertIn("flipped triangle", joined)

    def test_gate_b_catches_non_integer_period_mult(self) -> None:
        rig = make_valid_rig()
        _layer(rig, "bang_front")["sway"]["periodMult"] = 1.5

        report = auditor.audit_rig(rig, phases=12, grid=12)
        self.assertFalse(report["passed"])
        gate_b = report["gates"]["B"]
        self.assertFalse(gate_b["passed"])
        joined = "\n".join(gate_b["failures"])
        self.assertIn("periodMult=1.5", joined)
        self.assertIn("loop wrap discontinuity", joined)

    def test_gate_c_catches_blink_pendulum_mismatch(self) -> None:
        rig = make_valid_rig()
        _layer(rig, "blink")["motion"]["pendulumDeg"] = 0.2

        report = auditor.audit_rig(rig, phases=12, grid=12)
        self.assertFalse(report["passed"])
        gate_c = report["gates"]["C"]
        self.assertFalse(gate_c["passed"])
        self.assertTrue(any("pendulumDeg" in msg for msg in gate_c["failures"]))

    def test_gate_f_catches_wide_rx_and_positive_breath_swell(self) -> None:
        rig_wide = make_valid_rig()
        _layer(rig_wide, "body")["chestBounce"]["rx"] = 0.11
        report_wide = auditor.audit_rig(rig_wide, phases=12, grid=12)
        self.assertFalse(report_wide["passed"])
        gate_f_wide = report_wide["gates"]["F"]
        self.assertFalse(gate_f_wide["passed"])
        self.assertTrue(any("chestBounce.rx" in msg for msg in gate_f_wide["failures"]))
        self.assertTrue(any("left_shoulder" in msg and ">= 0.2px" in msg for msg in gate_f_wide["failures"]))

        rig_swell = make_valid_rig()
        _layer(rig_swell, "body")["chestBounce"]["breathSwell"] = 0.015
        report_swell = auditor.audit_rig(rig_swell, phases=12, grid=12)
        self.assertFalse(report_swell["passed"])
        gate_f_swell = report_swell["gates"]["F"]
        self.assertFalse(gate_f_swell["passed"])
        self.assertTrue(any("breathSwell" in msg for msg in gate_f_swell["failures"]))
        self.assertTrue(any("left_shoulder" in msg and ">= 0.2px" in msg for msg in gate_f_swell["failures"]))

    def test_gate_u_catches_insufficient_underlap_px(self) -> None:
        rig = make_valid_rig()
        _layer(rig, "head")["underlapPx"] = 5

        report = auditor.audit_rig(rig, phases=12, grid=12)
        self.assertFalse(report["passed"])
        gate_u = report["gates"]["U"]
        self.assertFalse(gate_u["passed"])
        self.assertTrue(any("head: underlapPx=5.00 < required" in msg for msg in gate_u["failures"]))

    def test_gate_s6_catches_mismatched_accessory_host_binding(self) -> None:
        rig = make_valid_rig()
        hair_pin = _layer(rig, "hair_pin")
        hair_pin["pin"]["x0"] = 0.58
        hair_pin["motion"]["pendulumDeg"] = 0.0

        report = auditor.audit_rig(rig, phases=12, grid=12)
        self.assertFalse(report["passed"])
        gate_s6 = report["gates"]["S6"]
        self.assertFalse(gate_s6["passed"])
        joined = "\n".join(gate_s6["failures"])
        self.assertIn("pin root", joined)
        self.assertIn("pendulumDeg", joined)

    def test_cli_json_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            rig_path = Path(tmpdir) / "portrait_rig.json"
            rig_path.write_text(json.dumps(make_valid_rig()), encoding="utf-8")

            stdout = io.StringIO()
            with patch("sys.stdout", stdout):
                code = auditor.main([str(rig_path), "--phases", "12", "--grid", "12", "--json"])
            self.assertEqual(code, 0)
            payload = json.loads(stdout.getvalue())
            self.assertTrue(payload["passed"])

            broken = make_valid_rig()
            _layer(broken, "head")["underlapPx"] = 2
            rig_path.write_text(json.dumps(broken), encoding="utf-8")
            stdout_fail = io.StringIO()
            with patch("sys.stdout", stdout_fail):
                code_fail = auditor.main([str(rig_path), "--json"])
            self.assertEqual(code_fail, 1)
            self.assertFalse(json.loads(stdout_fail.getvalue())["passed"])


if __name__ == "__main__":
    unittest.main()
