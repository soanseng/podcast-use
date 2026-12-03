from __future__ import annotations

import argparse
import array
import json
import math
import subprocess
from pathlib import Path

import pytest

from brand_audio import db_to_gain, envelope_expr, footer_envelope, header_envelope, wrap_episode

SR = 8000


def _tone(path: Path, seconds: float, freq: int = 440) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", f"sine=frequency={freq}:sample_rate=44100:duration={seconds}",
            "-ac", "2", str(path),
        ],
        check=True,
    )


def _decode(path: Path, *filters: str) -> array.array:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
    if filters:
        cmd += ["-af", ",".join(filters)]
    cmd += ["-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    return array.array("f", subprocess.run(cmd, capture_output=True, check=True).stdout)


def _rms_at(samples: array.array, t: float, width: float = 0.1) -> float:
    a = int((t - width / 2) * SR)
    chunk = samples[a : a + int(width * SR)]
    return math.sqrt(sum(v * v for v in chunk) / len(chunk))


def test_envelope_expr_ramps_and_holds(tmp_path: Path) -> None:
    tone = tmp_path / "tone.wav"
    _tone(tone, 6.0)
    expr = envelope_expr([(1.0, 1.0), (2.0, 0.1), (4.0, 0.1), (5.0, 1.0)])
    out = _decode(tone, f"volume='{expr}':eval=frame")
    full = _rms_at(out, 0.5)
    assert _rms_at(out, 3.0) / full == pytest.approx(0.1, rel=0.05)  # ducked hold
    assert _rms_at(out, 1.5) / full == pytest.approx(0.55, rel=0.1)  # linear midpoint
    assert _rms_at(out, 5.5) / full == pytest.approx(1.0, rel=0.05)  # held after last point


def test_envelope_rejects_non_increasing_times() -> None:
    with pytest.raises(ValueError):
        envelope_expr([(1.0, 1.0), (1.0, 0.5)])


def test_header_envelope_ducks_only_under_voice() -> None:
    points = header_envelope(lead=2.0, voice=10.0, tail=2.0, bed_db=-20.0, ramp=0.5)
    assert points[0] == (1.5, 1.0)
    assert points[1] == (2.0, pytest.approx(db_to_gain(-20.0)))
    assert points[2] == (12.0, pytest.approx(db_to_gain(-20.0)))
    assert points[3] == (12.5, 1.0)


def test_footer_envelope_without_overlap_is_full() -> None:
    assert footer_envelope(overlap=0.0, bed_db=-18.0, ramp=1.0) == [(0.0, 1.0)]


def test_wrap_places_footer_under_closing_talk(tmp_path: Path) -> None:
    episode, header, footer = tmp_path / "final.wav", tmp_path / "h.wav", tmp_path / "f.wav"
    _tone(episode, 10.0, 440)
    _tone(header, 2.0, 1000)
    _tone(footer, 5.0, 2000)
    output = tmp_path / "branded.wav"
    wrap_episode(
        argparse.Namespace(
            episode=episode, header=header, footer=footer, output=output,
            overlap=3.0, bed_db=-20.0, ramp=0.5,
        )
    )
    report = json.loads(output.with_suffix(".json").read_text())
    assert report["header_seconds"] == pytest.approx(2.0, abs=0.01)
    assert report["footer_start_seconds"] == pytest.approx(9.0, abs=0.01)  # 2 + 10 - 3
    assert report["total_seconds"] == pytest.approx(14.0, abs=0.01)

    footer_band = _decode(output, "bandpass=f=2000:w=200")
    talk_band = _decode(output, "bandpass=f=440:w=60")
    assert _rms_at(footer_band, 8.5) < 1e-3  # footer silent before overlap
    under = _rms_at(footer_band, 10.5)
    after = _rms_at(footer_band, 13.0)
    assert under / after == pytest.approx(db_to_gain(-20.0), rel=0.25)  # bed under talk
    assert _rms_at(talk_band, 1.0) < 1e-3  # talk starts after the header
    assert _rms_at(talk_band, 3.0) > 0.05
