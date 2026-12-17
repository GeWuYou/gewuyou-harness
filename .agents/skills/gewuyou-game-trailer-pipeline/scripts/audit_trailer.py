#!/usr/bin/env python3
"""Quantitative media QA gate (TRL001-TRL005) and contact-sheet generator for game trailers."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

VOLUME_MEAN_RE = re.compile(r"mean_volume:\s*(?P<val>-?\d+(?:\.\d+)?)\s*dB")
VOLUME_MAX_RE = re.compile(r"max_volume:\s*(?P<val>-?\d+(?:\.\d+)?)\s*dB")
CHAT_VARIANT_PREFIXES = ("wechat", "chat", "mobile")


class AuditError(RuntimeError):
    """Raised when required media tools or inputs are missing."""


def _require_tool(name: str) -> str:
    resolved = shutil.which(name)
    if not resolved:
        raise AuditError(f"Required media tool '{name}' not found on PATH.")
    return resolved


def parse_frame_rate(raw: str) -> float:
    """Parse ffprobe rational frame rate string like '60/1' or '30000/1001'."""
    if "/" in raw:
        num_s, den_s = raw.split("/", 1)
        num, den = float(num_s), float(den_s)
        return round(num / den, 2) if den > 0 else 0.0
    return round(float(raw), 2)


def probe_media(mp4_path: Path, *, check_volume: bool = True) -> dict[str, Any]:
    """Run ffprobe (and optional ffmpeg volumedetect) on an MP4 deliverable."""
    ffprobe = _require_tool("ffprobe")
    if not mp4_path.is_file():
        raise AuditError(f"Deliverable not found: {mp4_path}")

    proc = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(mp4_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AuditError(f"ffprobe failed for {mp4_path}: {proc.stderr.strip()}")

    data = json.loads(proc.stdout)
    streams = data.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    fmt = data.get("format") or {}
    duration = round(float(fmt.get("duration") or 0.0), 3)
    size_bytes = mp4_path.stat().st_size

    info: dict[str, Any] = {
        "path": str(mp4_path),
        "size_bytes": size_bytes,
        "size_mb": round(size_bytes / (1024.0 * 1024.0), 2),
        "duration_sec": duration,
        "video": None,
        "audio": None,
    }
    if v_stream is not None:
        info["video"] = {
            "codec": v_stream.get("codec_name"),
            "pix_fmt": v_stream.get("pix_fmt"),
            "width": int(v_stream.get("width") or 0),
            "height": int(v_stream.get("height") or 0),
            "fps": parse_frame_rate(str(v_stream.get("r_frame_rate") or "0/1")),
        }
    if a_stream is not None:
        audio_info: dict[str, Any] = {
            "codec": a_stream.get("codec_name"),
            "sample_rate": int(a_stream.get("sample_rate") or 0),
            "channels": int(a_stream.get("channels") or 0),
            "mean_volume_db": None,
            "max_volume_db": None,
        }
        if check_volume:
            ffmpeg = _require_tool("ffmpeg")
            vol = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", str(mp4_path), "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True,
                text=True,
                check=False,
            )
            mean_m = VOLUME_MEAN_RE.search(vol.stderr or "")
            max_m = VOLUME_MAX_RE.search(vol.stderr or "")
            if mean_m:
                audio_info["mean_volume_db"] = float(mean_m.group("val"))
            if max_m:
                audio_info["max_volume_db"] = float(max_m.group("val"))
        info["audio"] = audio_info
    return info


def evaluate_deliverable(
    name: str,
    probed: dict[str, Any],
    *,
    expected_width: int | None = None,
    expected_height: int | None = None,
    expected_fps: float | None = None,
    expected_duration: float | None = None,
    duration_tol: float = 0.25,
    max_mb: float | None = None,
    min_mean_db: float = -28.0,
    max_mean_db: float = -10.0,
    max_peak_db: float = -0.1,
    check_volume: bool = True,
) -> list[dict[str, str]]:
    """Evaluate TRL001-TRL004 gates on a single probed deliverable."""
    findings: list[dict[str, str]] = []

    def fail(gate: str, message: str) -> None:
        findings.append({"gate": gate, "target": name, "status": "FAIL", "message": message})

    video = probed.get("video")
    if not isinstance(video, dict):
        fail("TRL001", "Missing video stream.")
    else:
        if video.get("codec") != "h264":
            fail("TRL001", f"Expected h264 video codec, got {video.get('codec')!r}.")
        if video.get("pix_fmt") != "yuv420p":
            fail("TRL001", f"Expected yuv420p pixel format for cross-player compatibility, got {video.get('pix_fmt')!r}.")
        w, h = int(video.get("width") or 0), int(video.get("height") or 0)
        if w <= 0 or h <= 0:
            fail("TRL001", f"Invalid video dimensions: {w}x{h}.")
        if expected_width is not None and w != expected_width:
            fail("TRL001", f"Width mismatch: expected {expected_width}, got {w}.")
        if expected_height is not None and h != expected_height:
            fail("TRL001", f"Height mismatch: expected {expected_height}, got {h}.")
        fps = float(video.get("fps") or 0.0)
        if expected_fps is not None and abs(fps - expected_fps) > 0.5:
            fail("TRL001", f"FPS mismatch: expected {expected_fps} (+/-0.5), got {fps}.")

    duration = float(probed.get("duration_sec") or 0.0)
    if duration <= 0.0:
        fail("TRL002", f"Invalid non-positive duration: {duration}s.")
    elif expected_duration is not None and abs(duration - expected_duration) > duration_tol:
        fail(
            "TRL002",
            f"Duration drift: expected {expected_duration:.2f}s (+/-{duration_tol:.2f}s), got {duration:.2f}s.",
        )

    size_bytes = int(probed.get("size_bytes") or 0)
    size_mb = float(probed.get("size_mb") or 0.0)
    if size_bytes <= 0:
        fail("TRL003", "Deliverable file is empty (0 bytes).")
    if max_mb is not None and size_mb > max_mb:
        fail("TRL003", f"File size {size_mb:.2f} MB exceeds cap {max_mb:.2f} MB.")

    audio = probed.get("audio")
    if not isinstance(audio, dict):
        fail("TRL004", "Missing audio stream.")
    else:
        if audio.get("codec") != "aac":
            fail("TRL004", f"Expected aac audio codec, got {audio.get('codec')!r}.")
        if int(audio.get("sample_rate") or 0) != 48000:
            fail("TRL004", f"Expected 48000 Hz audio sample rate, got {audio.get('sample_rate')}.")
        if int(audio.get("channels") or 0) < 2:
            fail("TRL004", f"Expected stereo (>=2ch) audio, got {audio.get('channels')}ch.")
        if check_volume:
            mean_db = audio.get("mean_volume_db")
            peak_db = audio.get("max_volume_db")
            if mean_db is None or peak_db is None:
                fail("TRL004", "volumedetect did not report mean/max volume.")
            else:
                if not (min_mean_db <= float(mean_db) <= max_mean_db):
                    fail(
                        "TRL004",
                        f"Mean loudness {mean_db:.1f} dB outside [{min_mean_db:.1f}, {max_mean_db:.1f}] dB.",
                    )
                if float(peak_db) > max_peak_db:
                    fail("TRL004", f"Audio peak {peak_db:.1f} dB exceeds ceiling {max_peak_db:.1f} dB (clipping risk).")

    return findings


def audit_raw_captures(raw_dir: Path, *, min_wav_peak: float = 0.005) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Evaluate TRL005 against raw shot_meta.json files under raw_dir."""
    if not raw_dir.is_dir():
        raise AuditError(f"Raw capture directory not found: {raw_dir}")

    meta_files = sorted(raw_dir.rglob("shot_meta.json"))
    if not meta_files:
        return [], [{"gate": "TRL005", "target": str(raw_dir), "status": "FAIL", "message": "No shot_meta.json files found."}]

    shots: list[dict[str, Any]] = []
    findings: list[dict[str, str]] = []
    for meta_path in meta_files:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        shot_label = f"{data.get('locale', 'unknown')}/{data.get('shot_id', meta_path.parent.name)}"
        shots.append(data)

        captured = int(data.get("captured_png_count") or 0)
        target = int(data.get("target_frames") or 0)
        if target > 0 and captured < target:
            findings.append({
                "gate": "TRL005",
                "target": shot_label,
                "status": "FAIL",
                "message": f"Captured {captured} PNG frames < target {target} frames.",
            })

        sr = int(data.get("wav_sample_rate") or 0)
        peak = float(data.get("wav_peak") or 0.0)
        allow_silent = bool(data.get("allow_silent", False))
        if not allow_silent:
            if sr != 48000:
                findings.append({
                    "gate": "TRL005",
                    "target": shot_label,
                    "status": "FAIL",
                    "message": f"Expected 48000 Hz raw SFX WAV, got {sr} Hz.",
                })
            if peak < min_wav_peak:
                findings.append({
                    "gate": "TRL005",
                    "target": shot_label,
                    "status": "FAIL",
                    "message": f"Raw SFX WAV peak {peak:.5f} < {min_wav_peak:.5f} (check Dummy driver or muted SFX bus).",
                })
    return shots, findings


def resolve_manifest_path(raw_path: str, manifest_dir: Path, base_dir: Path | None) -> Path:
    """Resolve deliverable path from manifest (relative, base_dir fallback, or absolute)."""
    candidate = Path(raw_path)
    if candidate.is_file():
        return candidate
    if base_dir is not None:
        by_name = base_dir / candidate.name
        if by_name.is_file():
            return by_name
        joined = base_dir / candidate
        if joined.is_file():
            return joined
    near_manifest = manifest_dir / candidate
    if near_manifest.is_file():
        return near_manifest
    near_name = manifest_dir / candidate.name
    if near_name.is_file():
        return near_name
    return candidate if candidate.is_absolute() else near_manifest


def audit_manifest(
    manifest_path: Path,
    *,
    base_dir: Path | None = None,
    duration_tol: float = 0.25,
    max_mb_override: float | None = None,
    min_mean_db: float = -28.0,
    max_mean_db: float = -10.0,
    max_peak_db: float = -0.1,
    check_volume: bool = True,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Audit every deliverable declared in a trailer_manifest.json."""
    if not manifest_path.is_file():
        raise AuditError(f"Manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    deliverables = manifest.get("deliverables")
    if not isinstance(deliverables, dict) or not deliverables:
        raise AuditError(f"Manifest has no deliverables mapping: {manifest_path}")

    target_dur = manifest.get("target_duration_sec")
    probed_map: dict[str, Any] = {}
    findings: list[dict[str, str]] = []
    for variant, spec in deliverables.items():
        if not isinstance(spec, dict) or not spec.get("path"):
            findings.append({
                "gate": "TRL001",
                "target": str(variant),
                "status": "FAIL",
                "message": "Manifest deliverable entry missing 'path'.",
            })
            continue
        resolved = resolve_manifest_path(str(spec["path"]), manifest_path.parent, base_dir)
        probed = probe_media(resolved, check_volume=check_volume)
        probed_map[variant] = probed

        variant_max_mb = max_mb_override
        if variant_max_mb is None and str(variant).lower().startswith(CHAT_VARIANT_PREFIXES):
            variant_max_mb = 20.0
        exp_dur = float(target_dur) if target_dur is not None else (
            float(spec["duration_sec"]) if spec.get("duration_sec") is not None else None
        )
        findings.extend(
            evaluate_deliverable(
                str(variant),
                probed,
                expected_width=int(spec["width"]) if spec.get("width") is not None else None,
                expected_height=int(spec["height"]) if spec.get("height") is not None else None,
                expected_fps=float(spec["fps"]) if spec.get("fps") is not None else None,
                expected_duration=exp_dur,
                duration_tol=duration_tol,
                max_mb=variant_max_mb,
                min_mean_db=min_mean_db,
                max_mean_db=max_mean_db,
                max_peak_db=max_peak_db,
                check_volume=check_volume,
            )
        )
    return probed_map, findings


def generate_contact_sheet(mp4_path: Path, out_png: Path, *, cols: int = 4, rows: int = 3) -> Path:
    """Extract evenly spaced frames into a Lanczos-scaled QA contact sheet PNG."""
    ffmpeg = _require_tool("ffmpeg")
    probed = probe_media(mp4_path, check_volume=False)
    video = probed.get("video") or {}
    duration = max(1.0, float(probed.get("duration_sec") or 1.0))
    total = max(1, cols * rows)
    fps_sample = total / duration
    tile_w = 480 if int(video.get("width") or 0) >= int(video.get("height") or 0) else 270
    out_png.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "warning",
            "-i", str(mp4_path),
            "-vf", f"fps={fps_sample:.5f},scale={tile_w}:-1:flags=lanczos,tile={cols}x{rows}",
            "-frames:v", "1",
            str(out_png),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AuditError(f"ffmpeg contact-sheet failed for {mp4_path}: {proc.stderr.strip()}")
    return out_png


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    audit_p = sub.add_parser("audit", help="Run TRL001-TRL005 QA gates on trailer deliverables.")
    audit_p.add_argument("--manifest", type=Path, help="Path to trailer_manifest.json.")
    audit_p.add_argument("--base-dir", type=Path, help="Fallback directory for resolving manifest file paths.")
    audit_p.add_argument("--file", type=Path, action="append", default=[], help="Standalone MP4 file(s) to audit.")
    audit_p.add_argument("--raw-dir", type=Path, help="Optional raw shot capture directory for TRL005.")
    audit_p.add_argument("--width", type=int, default=None)
    audit_p.add_argument("--height", type=int, default=None)
    audit_p.add_argument("--fps", type=float, default=None)
    audit_p.add_argument("--duration", type=float, default=None)
    audit_p.add_argument("--duration-tol", type=float, default=0.25)
    audit_p.add_argument("--max-mb", type=float, default=None)
    audit_p.add_argument("--min-mean-db", type=float, default=-28.0)
    audit_p.add_argument("--max-mean-db", type=float, default=-10.0)
    audit_p.add_argument("--max-peak-db", type=float, default=-0.1)
    audit_p.add_argument("--min-wav-peak", type=float, default=0.005)
    audit_p.add_argument("--skip-volume", action="store_true")
    audit_p.add_argument("--json", action="store_true", help="Emit JSON report.")

    sheet_p = sub.add_parser("contact-sheet", help="Generate evenly spaced QA contact sheet PNG.")
    sheet_p.add_argument("mp4", type=Path, help="Input trailer MP4.")
    sheet_p.add_argument("--out", type=Path, required=True, help="Output PNG path.")
    sheet_p.add_argument("--cols", type=int, default=4)
    sheet_p.add_argument("--rows", type=int, default=3)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "contact-sheet":
            out = generate_contact_sheet(args.mp4, args.out, cols=args.cols, rows=args.rows)
            print(f"Contact sheet generated: {out}")
            return 0

        if not args.manifest and not args.file and not args.raw_dir:
            raise AuditError("Provide at least one of --manifest, --file, or --raw-dir.")

        deliverables: dict[str, Any] = {}
        findings: list[dict[str, str]] = []
        raw_shots: list[dict[str, Any]] = []
        check_volume = not args.skip_volume

        if args.manifest:
            m_probed, m_findings = audit_manifest(
                args.manifest,
                base_dir=args.base_dir,
                duration_tol=args.duration_tol,
                max_mb_override=args.max_mb,
                min_mean_db=args.min_mean_db,
                max_mean_db=args.max_mean_db,
                max_peak_db=args.max_peak_db,
                check_volume=check_volume,
            )
            deliverables.update(m_probed)
            findings.extend(m_findings)

        for mp4 in args.file:
            probed = probe_media(mp4, check_volume=check_volume)
            deliverables[mp4.name] = probed
            findings.extend(
                evaluate_deliverable(
                    mp4.name,
                    probed,
                    expected_width=args.width,
                    expected_height=args.height,
                    expected_fps=args.fps,
                    expected_duration=args.duration,
                    duration_tol=args.duration_tol,
                    max_mb=args.max_mb,
                    min_mean_db=args.min_mean_db,
                    max_mean_db=args.max_mean_db,
                    max_peak_db=args.max_peak_db,
                    check_volume=check_volume,
                )
            )

        if args.raw_dir:
            raw_shots, raw_findings = audit_raw_captures(args.raw_dir, min_wav_peak=args.min_wav_peak)
            findings.extend(raw_findings)

        report = {
            "status": "PASS" if not findings else "FAIL",
            "deliverables_checked": len(deliverables),
            "raw_shots_checked": len(raw_shots),
            "failure_count": len(findings),
            "deliverables": deliverables,
            "findings": findings,
        }
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(
                f"Trailer QA: {report['status']} "
                f"(deliverables={report['deliverables_checked']}, "
                f"raw_shots={report['raw_shots_checked']}, failures={report['failure_count']})"
            )
            for item in findings:
                print(f"  [{item['gate']}] {item['target']}: {item['message']}")
        return 0 if not findings else 1
    except AuditError as exc:
        print(f"Trailer QA error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
