#!/usr/bin/env python3
"""Layered procedural + CC0 sample audio pipeline: render, audit, and HTML audition."""

from __future__ import annotations

import argparse
import array
import base64
from dataclasses import dataclass
import hashlib
import html
import json
import math
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import wave
from zipfile import ZipFile

TWO_PI = 2.0 * math.pi

CATEGORY_RMS_DB: dict[str, tuple[float, float, float]] = {
    # category: (target_db, min_allowed_db, max_allowed_db)
    "explosion": (-20.0, -24.5, -15.5),
    "impact": (-23.0, -28.5, -17.5),
    "skill": (-24.0, -29.5, -18.5),
    "ui": (-25.0, -32.5, -19.5),
    "loop": (-28.0, -34.5, -22.5),
    "ambient": (-32.0, -40.5, -25.5),
}


@dataclass(frozen=True)
class AuditMetrics:
    file: str
    cue_id: str
    category: str
    sample_rate: int
    channels: int
    duration_ms: float
    dc_offset: float
    peak_db: float
    rms_db: float
    start_edge: float
    end_edge: float
    loop_seam_delta: float | None
    peak_time_ms: float
    beat_delta_ms: float | None
    issues: list[str]


def _poly_blep(t: float, dt: float) -> float:
    if dt <= 0.0:
        return 0.0
    if t < dt:
        x = t / dt
        return x + x - x * x - 1.0
    if t > 1.0 - dt:
        x = (t - 1.0) / dt
        return x * x + x + x + 1.0
    return 0.0


def _biquad_process(
    samples: list[float], sample_rate: int, filter_type: str, freq: float, q: float = 0.707
) -> list[float]:
    if not samples:
        return []
    freq = max(10.0, min(freq, sample_rate * 0.45))
    q = max(0.1, q)
    w0 = TWO_PI * freq / sample_rate
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = sin_w0 / (2.0 * q)

    if filter_type == "lowpass":
        b0 = (1.0 - cos_w0) * 0.5
        b1 = 1.0 - cos_w0
        b2 = b0
        a0 = 1.0 + alpha
        a1 = -2.0 * cos_w0
        a2 = 1.0 - alpha
    elif filter_type == "highpass":
        b0 = (1.0 + cos_w0) * 0.5
        b1 = -(1.0 + cos_w0)
        b2 = b0
        a0 = 1.0 + alpha
        a1 = -2.0 * cos_w0
        a2 = 1.0 - alpha
    elif filter_type == "bandpass":
        b0 = alpha
        b1 = 0.0
        b2 = -alpha
        a0 = 1.0 + alpha
        a1 = -2.0 * cos_w0
        a2 = 1.0 - alpha
    else:
        return list(samples)

    nb0, nb1, nb2 = b0 / a0, b1 / a0, b2 / a0
    na1, na2 = a1 / a0, a2 / a0
    out = [0.0] * len(samples)
    x1 = x2 = y1 = y2 = 0.0
    for i, x0 in enumerate(samples):
        y0 = nb0 * x0 + nb1 * x1 + nb2 * x2 - na1 * y1 - na2 * y2
        out[i] = y0
        x2, x1 = x1, x0
        y2, y1 = y1, y0
    return out


def _apply_filter(samples: list[float], sample_rate: int, flt: dict | None) -> list[float]:
    if not flt:
        return samples
    return _biquad_process(
        samples,
        sample_rate,
        str(flt.get("type", "lowpass")).lower(),
        float(flt.get("freq", 2000.0)),
        float(flt.get("q", 0.707)),
    )


def _envelope_value(t_sec: float, dur_sec: float, env: dict | None) -> float:
    if not env:
        att = min(0.004, dur_sec * 0.1)
        rel = min(0.015, dur_sec * 0.25)
        v = 1.0
        if att > 0.0 and t_sec < att:
            v *= t_sec / att
        if rel > 0.0 and t_sec > dur_sec - rel:
            v *= max(0.0, (dur_sec - t_sec) / rel)
        return v

    attack = max(0.0005, float(env.get("attackMs", 3.0)) / 1000.0)
    decay_ms = env.get("decayMs")
    if decay_ms is not None and "sustain" not in env:
        tau = max(0.001, float(decay_ms) / 1000.0)
        att_env = min(1.0, t_sec / attack)
        return att_env * math.exp(-max(0.0, t_sec - attack * 0.2) / tau)

    decay = max(0.001, float(env.get("decayMs", 40.0)) / 1000.0)
    sustain = max(0.0, min(1.0, float(env.get("sustain", 0.5))))
    release = max(0.002, float(env.get("releaseMs", 30.0)) / 1000.0)
    rel_start = max(attack, dur_sec - release)
    if t_sec < attack:
        base = t_sec / attack
    elif t_sec < attack + decay:
        frac = (t_sec - attack) / decay
        base = 1.0 - (1.0 - sustain) * frac
    else:
        base = sustain
    if t_sec > rel_start:
        base *= max(0.0, (dur_sec - t_sec) / max(0.0005, dur_sec - rel_start))
    return base


def _load_sample_mono(source_spec: str, sources_dir: Path | None, sample_rate: int) -> list[float]:
    if sources_dir is None:
        raise FileNotFoundError(f"Sample layer '{source_spec}' requires --sources-dir")
    if "::" in source_spec:
        archive_name, inner_name = source_spec.split("::", 1)
        archive_path = sources_dir / archive_name
        with ZipFile(archive_path) as zf:
            raw = zf.read(inner_name)
        suffix = Path(inner_name).suffix.lower()
    else:
        src_path = sources_dir / source_spec
        raw = src_path.read_bytes()
        suffix = src_path.suffix.lower()

    if suffix == ".wav" and not shutil.which("ffmpeg"):
        import io

        with wave.open(io.BytesIO(raw), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        if sw != 2:
            raise ValueError(f"Only 16-bit WAV supported without ffmpeg: {source_spec}")
        ints = array.array("h")
        ints.frombytes(frames)
        if sys.byteorder != "little":
            ints.byteswap()
        mono = [
            sum(ints[i + c] for c in range(ch)) / (ch * 32768.0)
            for i in range(0, len(ints), ch)
        ]
        if sr != sample_rate and mono:
            ratio = sr / sample_rate
            out_len = max(1, int(len(mono) / ratio))
            resampled = [0.0] * out_len
            for i in range(out_len):
                pos = i * ratio
                idx = int(pos)
                frac = pos - idx
                a = mono[min(idx, len(mono) - 1)]
                b = mono[min(idx + 1, len(mono) - 1)]
                resampled[i] = a + (b - a) * frac
            mono = resampled
    else:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError(f"ffmpeg is required to decode '{source_spec}'")
        proc = subprocess.run(
            [
                ffmpeg,
                "-loglevel",
                "error",
                "-i",
                "pipe:0",
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-f",
                "f32le",
                "pipe:1",
            ],
            input=raw,
            capture_output=True,
            check=True,
        )
        floats = array.array("f")
        floats.frombytes(proc.stdout)
        if sys.byteorder != "little":
            floats.byteswap()
        mono = list(floats)

    if not mono:
        return []
    mean = sum(mono) / len(mono)
    mono = [x - mean for x in mono]
    peak = max(abs(x) for x in mono) or 1.0
    threshold = peak * 0.03
    first = 0
    for i, x in enumerate(mono):
        if abs(x) > threshold:
            first = max(0, i - int(sample_rate * 0.0005))
            break
    mono = mono[first:]
    peak = max((abs(x) for x in mono), default=1.0) or 1.0
    return [x / peak for x in mono]


def _render_layer(
    layer: dict,
    sample_rate: int,
    cue_dur_ms: float,
    variant_index: int,
    rng: random.Random,
    sources_dir: Path | None,
    sample_cache: dict[str, list[float]],
) -> tuple[int, list[float]]:
    ltype = str(layer.get("type", "osc")).lower()
    delay_ms = float(layer.get("delayMs", 0.0))
    dur_ms = float(layer.get("durationMs", max(10.0, cue_dur_ms - delay_ms)))
    gain = float(layer.get("gain", 0.5))
    pitch_scale = 1.0 + (rng.uniform(-0.04, 0.04) if variant_index > 0 else 0.0)
    if layer.get("lockPitch"):
        pitch_scale = 1.0

    start_idx = max(0, int(delay_ms * sample_rate / 1000.0))
    n = max(1, int(dur_ms * sample_rate / 1000.0))
    dur_sec = n / sample_rate
    buf = [0.0] * n

    if ltype == "osc":
        wf = str(layer.get("waveform", "sine")).lower()
        f0 = float(layer.get("freqStart", layer.get("freq", 440.0))) * pitch_scale
        f1 = float(layer.get("freqEnd", f0)) * (pitch_scale if "freqEnd" in layer else 1.0)
        curve = str(layer.get("curve", "linear")).lower()
        env = layer.get("env")
        phase = 0.0
        for i in range(n):
            u = i / max(1, n - 1)
            if curve == "sqrt":
                freq = f0 + (f1 - f0) * math.sqrt(u)
            elif curve == "exp" and f0 > 0.0 and f1 > 0.0:
                freq = f0 * ((f1 / f0) ** u)
            else:
                freq = f0 + (f1 - f0) * u
            dt = max(0.0, freq / sample_rate)
            phase = (phase + dt) % 1.0
            if wf == "square":
                s = (1.0 if phase < 0.5 else -1.0) + _poly_blep(phase, dt) - _poly_blep((phase + 0.5) % 1.0, dt)
            elif wf == "saw":
                s = (2.0 * phase - 1.0) - _poly_blep(phase, dt)
            elif wf == "triangle":
                s = 4.0 * abs(phase - 0.5) - 1.0
            else:
                s = math.sin(TWO_PI * phase)
            buf[i] = s * _envelope_value(i / sample_rate, dur_sec, env) * gain

    elif ltype == "fm":
        c0 = float(layer.get("carrierHz", 440.0)) * pitch_scale
        c1 = float(layer.get("carrierEndHz", c0)) * (pitch_scale if "carrierEndHz" in layer else 1.0)
        m_hz = float(layer.get("modHz", c0 * 1.5)) * pitch_scale
        m_idx = float(layer.get("modIndex", 2.5))
        m_decay = max(0.005, float(layer.get("modDecayMs", dur_ms * 0.6)) / 1000.0)
        env = layer.get("env")
        c_phase = 0.0
        m_phase = 0.0
        for i in range(n):
            t_sec = i / sample_rate
            u = i / max(1, n - 1)
            c_freq = c0 + (c1 - c0) * u
            c_phase += TWO_PI * c_freq / sample_rate
            m_phase += TWO_PI * m_hz / sample_rate
            idx_now = m_idx * math.exp(-t_sec / m_decay)
            s = math.sin(c_phase + idx_now * math.sin(m_phase))
            buf[i] = s * _envelope_value(t_sec, dur_sec, env) * gain

    elif ltype == "modal":
        partials = layer.get("partials", [])
        att = max(0.0005, float(layer.get("attackMs", 1.5)) / 1000.0)
        for p in partials:
            base_hz = float(p.get("freq", 440.0)) * pitch_scale
            p_gain = float(p.get("gain", 0.5)) * gain
            decay_s = max(0.004, float(p.get("decayMs", 80.0)) / 1000.0)
            drop_hz = float(p.get("dropHz", 0.0))
            p_delay = max(0, int(float(p.get("delayMs", 0.0)) * sample_rate / 1000.0))
            for i in range(p_delay, n):
                t_sec = (i - p_delay) / sample_rate
                phase = TWO_PI * (base_hz * t_sec + drop_hz * 0.022 * (1.0 - math.exp(-t_sec / 0.022)))
                env_v = min(1.0, t_sec / att) * math.exp(-t_sec / decay_s)
                buf[i] += math.sin(phase) * p_gain * env_v

    elif ltype == "noise":
        color = str(layer.get("color", "white")).lower()
        env = layer.get("env")
        flutter_ms = float(layer.get("flutterMs", 0.0))
        b0 = b1 = b2 = 0.0
        flutter_step = max(1, int(flutter_ms * sample_rate / 1000.0)) if flutter_ms > 0 else 0
        fl_prev = rng.uniform(0.55, 1.0)
        fl_next = rng.uniform(0.55, 1.0)
        for i in range(n):
            w = rng.uniform(-1.0, 1.0)
            if color == "pink":
                b0 = 0.99765 * b0 + w * 0.0990460
                b1 = 0.96300 * b1 + w * 0.2965164
                b2 = 0.57000 * b2 + w * 1.0526913
                s = (b0 + b1 + b2 + w * 0.1848) * 0.22
            elif color == "crackle":
                s = w * (1.0 if abs(w) > 0.88 else 0.06)
            else:
                s = w
            if flutter_step > 0:
                pos = i % flutter_step
                if pos == 0 and i > 0:
                    fl_prev = fl_next
                    fl_next = rng.uniform(0.52, 1.0)
                s *= fl_prev + (fl_next - fl_prev) * (pos / flutter_step)
            buf[i] = s * _envelope_value(i / sample_rate, dur_sec, env) * gain

    elif ltype == "pluck":
        freq = max(30.0, float(layer.get("freq", 220.0)) * pitch_scale)
        damping = max(0.85, min(0.999, float(layer.get("damping", 0.988))))
        brightness = max(0.1, min(0.95, float(layer.get("brightness", 0.5))))
        period = max(2, int(round(sample_rate / freq)))
        ring = [rng.uniform(-1.0, 1.0) for _ in range(period)]
        for i in range(n):
            idx = i % period
            nxt = (idx + 1) % period
            val = ring[idx]
            buf[i] = val * gain
            ring[idx] = damping * (brightness * val + (1.0 - brightness) * ring[nxt])

    elif ltype == "sample":
        variant_sources = layer.get("variantSources")
        if variant_sources and isinstance(variant_sources, list):
            source_name = str(variant_sources[variant_index % len(variant_sources)])
        else:
            source_name = str(layer.get("source", ""))
        if not source_name:
            return start_idx, []
        if source_name not in sample_cache:
            sample_cache[source_name] = _load_sample_mono(source_name, sources_dir, sample_rate)
        src = sample_cache[source_name]
        if not src:
            return start_idx, []
        speed = float(layer.get("speed", 1.0)) * pitch_scale
        offset_samples = float(layer.get("offsetMs", 0.0)) * sample_rate / 1000.0
        att_samples = max(1.0, float(layer.get("attackMs", 1.0)) * sample_rate / 1000.0)
        for i in range(n):
            pos = offset_samples + i * speed
            if pos >= len(src) - 1:
                break
            idx = int(pos)
            frac = pos - idx
            s = src[idx] + (src[idx + 1] - src[idx]) * frac
            att_v = min(1.0, i / att_samples)
            buf[i] = s * att_v * gain

    buf = _apply_filter(buf, sample_rate, layer.get("filter"))
    return start_idx, buf


def _finalize_buffer(
    samples: list[float],
    sample_rate: int,
    category: str,
    loop: bool,
    highpass_hz: float,
    lowpass_hz: float,
    peak_ceiling_db: float,
    target_rms_override: float | None = None,
) -> list[float]:
    if not samples:
        return [0.0]
    x = list(samples)
    if highpass_hz > 0:
        x = _biquad_process(x, sample_rate, "highpass", highpass_hz, 0.707)
    if lowpass_hz > 0:
        x = _biquad_process(x, sample_rate, "lowpass", lowpass_hz, 0.707)

    mean = sum(x) / len(x)
    x = [v - mean for v in x]

    if loop and len(x) > 64:
        # Seamless crossfade wrap using extra tail folded into the loop start
        xfade = min(len(x) // 6, max(32, int(sample_rate * 0.12)))
        out_len = len(x) - xfade
        if out_len >= 64:
            wrapped = x[:out_len]
            for i in range(xfade):
                u = i / xfade
                fade_in = math.sin(u * math.pi * 0.5)
                fade_out = math.cos(u * math.pi * 0.5)
                wrapped[i] = wrapped[i] * fade_in + x[out_len + i] * fade_out
            x = wrapped
    else:
        fade_in = min(len(x) // 8, max(8, int(sample_rate * 0.002)))
        fade_out = min(len(x) // 3, max(16, int(sample_rate * 0.015)))
        for i in range(fade_in):
            x[i] *= i / fade_in
        for i in range(fade_out):
            u = i / fade_out
            x[len(x) - 1 - i] *= math.sin(u * math.pi * 0.5) ** 2

    # Compute strongest 60ms sliding window RMS (or whole clip if shorter)
    win = min(len(x), max(1, int(sample_rate * 0.06)))
    sq = [v * v for v in x]
    window_sum = sum(sq[:win])
    max_window_sum = window_sum
    for i in range(win, len(sq)):
        window_sum += sq[i] - sq[i - win]
        if window_sum > max_window_sum:
            max_window_sum = window_sum
    active_rms = math.sqrt(max(1e-12, max_window_sum / win))
    whole_rms = math.sqrt(max(1e-12, sum(sq) / len(sq)))
    measure_rms = whole_rms if loop else active_rms

    target_db = target_rms_override if target_rms_override is not None else CATEGORY_RMS_DB.get(category, (-24.0, -30.0, -18.0))[0]
    target_linear = 10.0 ** (target_db / 20.0)
    ceiling_linear = 10.0 ** (peak_ceiling_db / 20.0)
    peak = max(abs(v) for v in x) or 1e-9
    scale = min(target_linear / measure_rms, ceiling_linear / peak)
    x = [math.tanh((v * scale) * 1.05) / math.tanh(1.05) for v in x]
    # Hard safety cap under ceiling
    post_peak = max(abs(v) for v in x) or 1e-9
    if post_peak > ceiling_linear:
        ratio = ceiling_linear / post_peak
        x = [v * ratio for v in x]
    return x


def _write_wav(path: Path, samples: list[float], sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = array.array("h", (max(-32767, min(32767, int(round(v * 32767.0)))) for v in samples))
    if sys.byteorder != "little":
        pcm.byteswap()
    with wave.open(str(path), "wb") as wf:
        wf.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
        wf.writeframes(pcm.tobytes())


def _read_wav(path: Path) -> tuple[int, int, list[float]]:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if sw != 2:
        raise ValueError(f"Unsupported sample width {sw} bytes in {path}")
    ints = array.array("h")
    ints.frombytes(raw)
    if sys.byteorder != "little":
        ints.byteswap()
    if ch == 1:
        return sr, ch, [v / 32768.0 for v in ints]
    mono = [sum(ints[i + c] for c in range(ch)) / (ch * 32768.0) for i in range(0, len(ints), ch)]
    return sr, ch, mono


def render_recipes(
    recipes_path: Path,
    out_dir: Path,
    sources_dir: Path | None = None,
    manifest_path: Path | None = None,
    res_prefix: str = "res://assets/audio/sfx",
    sha256_path: Path | None = None,
) -> dict:
    spec = json.loads(recipes_path.read_text(encoding="utf-8"))
    sample_rate = int(spec.get("sampleRate", 24000))
    peak_ceiling_db = float(spec.get("peakCeilingDb", -1.0))
    highpass_hz = float(spec.get("highpassHz", 40.0))
    lowpass_hz = float(spec.get("lowpassHz", 8500.0))
    res_prefix = res_prefix.rstrip("/")

    sample_cache: dict[str, list[float]] = {}
    manifest_cues: list[dict] = []
    sha_lines: list[str] = []

    for cue in spec.get("cues", []):
        cue_id = str(cue["id"])
        category = str(cue.get("category", "impact")).lower()
        duration_ms = float(cue.get("durationMs", 200.0))
        variants = max(1, int(cue.get("variants", 1)))
        loop = bool(cue.get("loop", False))
        base_seed = int(cue.get("seed", sum(ord(ch) for ch in cue_id) * 131 + 17))
        target_rms = float(cue["targetRmsDb"]) if "targetRmsDb" in cue else None
        extra_ms = 140.0 if loop else 0.0
        total_samples = max(64, int((duration_ms + extra_ms) * sample_rate / 1000.0))

        variant_paths: list[str] = []
        for v_idx in range(variants):
            rng = random.Random(base_seed + v_idx * 9973)
            mix = [0.0] * total_samples
            for layer in cue.get("layers", []):
                start_idx, l_buf = _render_layer(
                    layer,
                    sample_rate,
                    duration_ms + extra_ms,
                    v_idx,
                    rng,
                    sources_dir,
                    sample_cache,
                )
                end_idx = min(total_samples, start_idx + len(l_buf))
                for i in range(start_idx, end_idx):
                    mix[i] += l_buf[i - start_idx]

            final = _finalize_buffer(
                mix,
                sample_rate,
                category,
                loop,
                highpass_hz,
                lowpass_hz,
                peak_ceiling_db,
                target_rms_override=target_rms,
            )
            suffix = "" if v_idx == 0 else f"_{v_idx + 1}"
            filename = str(cue.get("fileName", f"{cue_id}{suffix}.wav")) if variants == 1 and "fileName" in cue else f"{cue_id}{suffix}.wav"
            out_file = out_dir / filename
            _write_wav(out_file, final, sample_rate)
            digest = hashlib.sha256(out_file.read_bytes()).hexdigest()
            sha_lines.append(f"{digest}  {filename}")
            variant_paths.append(f"{res_prefix}/{filename}")

        entry: dict = {
            "cueId": cue_id,
            "category": category,
            "loop": loop,
            "variants": variant_paths,
            "voiceGroup": str(cue.get("voiceGroup", "Interface" if category == "ui" else "Combat")),
            "priority": int(cue.get("priority", 0)),
            "minIntervalMsec": int(cue.get("minIntervalMsec", 45 if category == "ui" else 60)),
            "maxConcurrentSameCue": int(cue.get("maxConcurrentSameCue", 2 if category == "ui" else 3)),
            "gainDb": float(cue.get("gainDb", 0.0)),
            "pitchJitter": float(cue.get("pitchJitter", 0.03 if category == "ui" else 0.05)),
            "volumeJitterDb": float(cue.get("volumeJitterDb", 0.5 if category == "ui" else 1.0)),
            "bus": str(cue.get("bus", "Ambient" if category == "ambient" else ("UI" if category == "ui" else "SFX"))),
        }
        manifest_cues.append(entry)

    manifest = {
        "schemaVersion": 1,
        "sampleRate": sample_rate,
        "cues": manifest_cues,
    }
    if manifest_path is not None:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if sha256_path is not None:
        sha256_path.parent.mkdir(parents=True, exist_ok=True)
        sha256_path.write_text("\n".join(sorted(sha_lines)) + "\n", encoding="utf-8")
    return manifest


def audit_audio(
    audio_dir: Path,
    manifest_path: Path | None = None,
    vfx_beats_path: Path | None = None,
    peak_ceiling_db: float = -0.95,
) -> list[AuditMetrics]:
    beats: dict[str, float] = {}
    if vfx_beats_path is not None and vfx_beats_path.is_file():
        beats = {str(k): float(v) for k, v in json.loads(vfx_beats_path.read_text(encoding="utf-8")).items()}

    entries: list[tuple[Path, str, str, bool]] = []
    if manifest_path is not None and manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for cue in manifest.get("cues", []):
            cue_id = str(cue["cueId"])
            cat = str(cue.get("category", "impact")).lower()
            loop = bool(cue.get("loop", False))
            for vp in cue.get("variants", []):
                fname = Path(str(vp)).name
                entries.append((audio_dir / fname, cue_id, cat, loop))
    else:
        for wav_file in sorted(audio_dir.glob("*.wav")):
            entries.append((wav_file, wav_file.stem, "impact", False))

    results: list[AuditMetrics] = []
    for path, cue_id, cat, loop in entries:
        issues: list[str] = []
        if not path.is_file():
            results.append(
                AuditMetrics(
                    file=path.name,
                    cue_id=cue_id,
                    category=cat,
                    sample_rate=0,
                    channels=0,
                    duration_ms=0.0,
                    dc_offset=0.0,
                    peak_db=-120.0,
                    rms_db=-120.0,
                    start_edge=0.0,
                    end_edge=0.0,
                    loop_seam_delta=None,
                    peak_time_ms=0.0,
                    beat_delta_ms=None,
                    issues=["missing file"],
                )
            )
            continue

        sr, ch, samples = _read_wav(path)
        n = len(samples)
        if n == 0:
            issues.append("empty audio")
            samples = [0.0]
            n = 1
        if any(not math.isfinite(v) for v in samples):
            issues.append("non-finite samples")
        dc = abs(sum(samples) / n)
        if dc > 0.01:
            issues.append(f"DC offset too high ({dc:.4f})")

        peak_val = 0.0
        peak_idx = 0
        for i, v in enumerate(samples):
            av = abs(v)
            if av > peak_val:
                peak_val = av
                peak_idx = i
        peak_db = 20.0 * math.log10(max(1e-9, peak_val))
        if peak_val < 0.005:
            issues.append(f"nearly silent (peak {peak_db:.1f} dBFS)")
        if peak_db > peak_ceiling_db:
            issues.append(f"peak exceeds ceiling ({peak_db:.2f} > {peak_ceiling_db:.2f} dBFS)")

        win = min(n, max(1, int(sr * 0.06)))
        sq = [v * v for v in samples]
        if loop:
            rms_val = math.sqrt(max(1e-12, sum(sq) / n))
        else:
            wsum = sum(sq[:win])
            best = wsum
            for i in range(win, n):
                wsum += sq[i] - sq[i - win]
                if wsum > best:
                    best = wsum
            rms_val = math.sqrt(max(1e-12, best / win))
        rms_db = 20.0 * math.log10(rms_val)
        _, min_db, max_db = CATEGORY_RMS_DB.get(cat, (-24.0, -34.0, -15.0))
        if rms_db < min_db or rms_db > max_db:
            issues.append(f"RMS {rms_db:.1f} dBFS outside {cat} band [{min_db:.1f}, {max_db:.1f}]")

        start_edge = abs(samples[0])
        end_edge = abs(samples[-1])
        loop_seam: float | None = None
        if loop:
            loop_seam = abs(samples[-1] - samples[0])
            if loop_seam > 0.08:
                issues.append(f"loop seam discontinuity ({loop_seam:.3f})")
        else:
            if start_edge > 0.08:
                issues.append(f"start click edge ({start_edge:.3f})")
            if end_edge > 0.08:
                issues.append(f"end click/cut edge ({end_edge:.3f})")

        peak_time_ms = peak_idx * 1000.0 / max(1, sr)
        beat_delta: float | None = None
        if cue_id in beats:
            beat_delta = abs(peak_time_ms - beats[cue_id])
            if beat_delta > 25.0:
                issues.append(f"peak {peak_time_ms:.1f}ms misses beat {beats[cue_id]:.1f}ms by {beat_delta:.1f}ms")

        results.append(
            AuditMetrics(
                file=path.name,
                cue_id=cue_id,
                category=cat,
                sample_rate=sr,
                channels=ch,
                duration_ms=n * 1000.0 / max(1, sr),
                dc_offset=dc,
                peak_db=peak_db,
                rms_db=rms_db,
                start_edge=start_edge,
                end_edge=end_edge,
                loop_seam_delta=loop_seam,
                peak_time_ms=peak_time_ms,
                beat_delta_ms=beat_delta,
                issues=issues,
            )
        )
    return results


def build_audition_html(
    audio_dir: Path, manifest_path: Path, out_html: Path, bgm_path: Path | None = None
) -> Path:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cue_payload: list[dict] = []
    for cue in manifest.get("cues", []):
        variants_data: list[dict] = []
        for vp in cue.get("variants", []):
            fname = Path(str(vp)).name
            fpath = audio_dir / fname
            if not fpath.is_file():
                continue
            b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
            variants_data.append({"name": fname, "dataUri": f"data:audio/wav;base64,{b64}"})
        cue_payload.append(
            {
                "cueId": cue["cueId"],
                "category": cue.get("category", "impact"),
                "loop": bool(cue.get("loop", False)),
                "bus": cue.get("bus", "SFX"),
                "variants": variants_data,
            }
        )

    bgm_uri = ""
    bgm_label = "None"
    if bgm_path is not None and bgm_path.is_file():
        mime = "audio/ogg" if bgm_path.suffix.lower() == ".ogg" else "audio/wav"
        bgm_uri = f"data:{mime};base64,{base64.b64encode(bgm_path.read_bytes()).decode('ascii')}"
        bgm_label = bgm_path.name

    payload_json = json.dumps({"cues": cue_payload, "bgmUri": bgm_uri, "bgmLabel": bgm_label})
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Audio Audition Workbench</title>
<style>
  body {{ font-family: system-ui, sans-serif; background:#0f131a; color:#e6edf3; margin:0; padding:20px; }}
  header {{ display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; border-bottom:1px solid #263042; padding-bottom:12px; margin-bottom:16px; }}
  .controls {{ display:flex; gap:10px; align-items:center; flex-wrap:wrap; }}
  button {{ background:#1f2a3c; color:#e6edf3; border:1px solid #384a68; border-radius:6px; padding:6px 10px; cursor:pointer; }}
  button:hover {{ background:#2a3952; }}
  button.active {{ background:#22543d; border-color:#48bb78; }}
  button.revise {{ background:#744210; border-color:#ecc94b; }}
  button.drop {{ background:#742a2a; border-color:#f56565; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(360px,1fr)); gap:12px; }}
  .card {{ background:#161c26; border:1px solid #263042; border-radius:8px; padding:12px; display:flex; flex-direction:column; gap:8px; }}
  .meta {{ font-size:12px; color:#93a4bc; display:flex; gap:8px; flex-wrap:wrap; }}
  input[type=text] {{ width:100%; box-sizing:border-box; background:#0f131a; color:#e6edf3; border:1px solid #303d52; border-radius:4px; padding:6px; }}
</style>
</head>
<body>
<header>
  <div>
    <h2 style="margin:0">Audio Audition Workbench</h2>
    <div class="meta">Cues: {len(cue_payload)} · BGM: {html.escape(bgm_label)}</div>
  </div>
  <div class="controls">
    <button id="bgmToggle">Play BGM</button>
    <label>BGM Vol <input id="bgmVol" type="range" min="0" max="1" step="0.05" value="0.35" /></label>
    <button id="copyFeedback">Copy Feedback JSON</button>
  </div>
</header>
<div id="grid" class="grid"></div>
<script>
const DATA = {payload_json};
const state = {{}};
const lastIdx = {{}};
const bgmAudio = DATA.bgmUri ? new Audio(DATA.bgmUri) : null;
if (bgmAudio) {{ bgmAudio.loop = true; bgmAudio.volume = 0.35; }}
document.getElementById("bgmToggle").onclick = () => {{
  if (!bgmAudio) return;
  if (bgmAudio.paused) {{ bgmAudio.play(); document.getElementById("bgmToggle").textContent = "Pause BGM"; }}
  else {{ bgmAudio.pause(); document.getElementById("bgmToggle").textContent = "Play BGM"; }}
}};
document.getElementById("bgmVol").oninput = (e) => {{ if (bgmAudio) bgmAudio.volume = Number(e.target.value); }};
function playUri(uri, loop=false, startAt=0) {{
  const a = new Audio(uri);
  a.loop = loop;
  a.onloadedmetadata = () => {{ if (startAt > 0 && a.duration > startAt) a.currentTime = startAt; a.play(); }};
  if (startAt <= 0) a.play();
  return a;
}}
function nextVariant(cue) {{
  const n = cue.variants.length;
  if (n <= 1) return 0;
  let idx = Math.floor(Math.random() * n);
  if (idx === lastIdx[cue.cueId]) idx = (idx + 1) % n;
  lastIdx[cue.cueId] = idx;
  return idx;
}}
const grid = document.getElementById("grid");
for (const cue of DATA.cues) {{
  state[cue.cueId] = {{ status: "keep", note: "" }};
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <strong>${{cue.cueId}}</strong>
    <div class="meta"><span>cat: ${{cue.category}}</span><span>bus: ${{cue.bus}}</span><span>variants: ${{cue.variants.length}}</span><span>loop: ${{cue.loop}}</span></div>
    <div class="controls">
      <button data-act="play">Play Shuffle</button>
      <button data-act="rapid">Rapid ×4</button>
      ${{cue.loop ? '<button data-act="seam">Loop Seam</button>' : ''}}
    </div>
    <div class="controls">
      <button data-st="keep" class="active">Keep</button>
      <button data-st="revise">Revise</button>
      <button data-st="drop">Drop</button>
    </div>
    <input type="text" placeholder="Listening notes..." />
  `;
  card.querySelector('[data-act="play"]').onclick = () => {{
    if (!cue.variants.length) return;
    playUri(cue.variants[nextVariant(cue)].dataUri, false);
  }};
  card.querySelector('[data-act="rapid"]').onclick = () => {{
    if (!cue.variants.length) return;
    for (let k = 0; k < 4; k++) setTimeout(() => playUri(cue.variants[nextVariant(cue)].dataUri, false), k * 120);
  }};
  const seamBtn = card.querySelector('[data-act="seam"]');
  if (seamBtn) seamBtn.onclick = () => {{
    if (!cue.variants.length) return;
    const a = new Audio(cue.variants[0].dataUri);
    a.loop = true;
    a.onloadedmetadata = () => {{ a.currentTime = Math.max(0, a.duration - 1.5); a.play(); setTimeout(() => a.pause(), 3500); }};
  }};
  for (const btn of card.querySelectorAll("[data-st]")) {{
    btn.onclick = () => {{
      state[cue.cueId].status = btn.dataset.st;
      for (const b of card.querySelectorAll("[data-st]")) b.className = "";
      btn.className = btn.dataset.st === "keep" ? "active" : btn.dataset.st;
    }};
  }}
  card.querySelector("input").oninput = (e) => {{ state[cue.cueId].note = e.target.value; }};
  grid.appendChild(card);
}}
document.getElementById("copyFeedback").onclick = () => {{
  navigator.clipboard?.writeText(JSON.stringify(state, null, 2));
}};
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(page, encoding="utf-8")
    return out_html


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hybrid procedural & layered audio pipeline CLI.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_render = sub.add_parser("render", help="Render recipe JSON into normalized WAV variants and manifest.")
    p_render.add_argument("recipes", type=Path)
    p_render.add_argument("--out", type=Path, required=True)
    p_render.add_argument("--sources-dir", type=Path, default=None)
    p_render.add_argument("--manifest", type=Path, default=None)
    p_render.add_argument("--res-prefix", type=str, default="res://assets/audio/sfx")
    p_render.add_argument("--sha256", type=Path, default=None)

    p_audit = sub.add_parser("audit", help="Run acoustic QA checks on rendered audio files.")
    p_audit.add_argument("audio_dir", type=Path)
    p_audit.add_argument("--manifest", type=Path, default=None)
    p_audit.add_argument("--vfx-beats", type=Path, default=None)
    p_audit.add_argument("--json", action="store_true", dest="as_json")

    p_audition = sub.add_parser("audition", help="Generate single-file HTML5 Web Audio audition page.")
    p_audition.add_argument("audio_dir", type=Path)
    p_audition.add_argument("--manifest", type=Path, required=True)
    p_audition.add_argument("--out", type=Path, required=True)
    p_audition.add_argument("--bgm", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.cmd == "render":
        manifest = render_recipes(
            args.recipes,
            args.out,
            sources_dir=args.sources_dir,
            manifest_path=args.manifest,
            res_prefix=args.res_prefix,
            sha256_path=args.sha256,
        )
        print(f"Rendered {len(manifest['cues'])} cue(s) to {args.out}")
        return 0

    if args.cmd == "audit":
        metrics = audit_audio(args.audio_dir, manifest_path=args.manifest, vfx_beats_path=args.vfx_beats)
        failed = [m for m in metrics if m.issues]
        if args.as_json:
            print(json.dumps([m.__dict__ for m in metrics], indent=2))
        else:
            for m in metrics:
                status = "FAIL" if m.issues else "PASS"
                detail = f" ({'; '.join(m.issues)})" if m.issues else ""
                print(f"[{status}] {m.file}: {m.duration_ms:.0f}ms rms={m.rms_db:.1f}dB peak={m.peak_db:.1f}dB{detail}")
            print(f"Audited {len(metrics)} file(s): {len(metrics) - len(failed)} passed, {len(failed)} failed.")
        return 1 if failed else 0

    if args.cmd == "audition":
        out = build_audition_html(args.audio_dir, args.manifest, args.out, bgm_path=args.bgm)
        print(f"Wrote audition page: {out}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
