from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

import render_reels
from render_reels import caption_length_warning


def test_caption_near_100_chars_has_no_warning() -> None:
    assert caption_length_warning("字" * 100) is None


@pytest.mark.parametrize("count", [20, 200])
def test_caption_far_from_100_chars_warns(count: int) -> None:
    warning = caption_length_warning("字" * count)
    assert warning is not None and str(count) in warning


def test_plan_without_caption_stops_before_rendering(
    edit_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = {
        "reels": [
            {"id": "reel_01", "source": "episode", "start": 0.0, "end": 40.0, "caption": "有說明"},
            {"id": "reel_02", "source": "episode", "start": 50.0, "end": 90.0, "caption": "  "},
        ]
    }
    (edit_dir / "reels_plan.json").write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv", ["render_reels.py", "episode.wav", "--edit-dir", str(edit_dir)]
    )

    with pytest.raises(SystemExit) as excinfo:
        render_reels.main()

    assert "reel_02" in str(excinfo.value)
    assert "reel_01" not in str(excinfo.value)
    assert not (edit_dir / "reels").exists()


def test_captions_file_lists_every_reel_with_its_title(edit_dir: Path) -> None:
    reels = [
        {"id": "reel_01", "title": "越努力越痛苦", "caption": "第一則說明"},
        {"id": "reel_02", "caption": "第二則說明"},
    ]
    output = edit_dir / "captions.md"

    render_reels.write_captions(reels, output)

    text = output.read_text(encoding="utf-8")
    assert "## reel_01 — 越努力越痛苦\n\n第一則說明" in text
    assert "## reel_02\n\n第二則說明" in text


def _decode_stereo(path: Path) -> tuple[list[int], list[int]]:
    import array
    import subprocess

    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "2", "-ar", "16000", "-"],
        check=True,
        capture_output=True,
    ).stdout
    samples = array.array("h", raw)
    return list(samples[0::2]), list(samples[1::2])


def _rms_db(samples: list[int]) -> float:
    import math

    mean = sum(s * s for s in samples) / max(1, len(samples))
    return 20 * math.log10(math.sqrt(mean) / 32768 + 1e-12)


def test_clip_audio_is_leveled_and_reaches_both_ears(tmp_path: Path) -> None:
    import subprocess

    # One-mic recording: quiet voice-like tone on the left only, silent right channel.
    source = tmp_path / "episode.wav"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
            "aevalsrc=0.02*sin(2*PI*220*t)*(1+0.5*sin(2*PI*3*t))|0:s=48000:d=4",
            str(source),
        ],
        check=True,
    )
    clip = tmp_path / "R1.m4a"

    render_reels.extract_audio_clip(source, 1.0, 3.0, clip)

    left, right = _decode_stereo(clip)
    assert abs(len(left) / 16000 - 2.0) < 0.05
    assert abs(_rms_db(left) - _rms_db(right)) < 0.5  # voice in both ears
    assert _rms_db(left) > _rms_db([int(32768 * 0.02 / 2**0.5)]) + 6  # louder than the raw source
    rate = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", str(clip)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    assert rate == "48000"  # loudnorm would otherwise push it to 96 kHz


def test_reel_video_keeps_the_full_audio_at_low_fps(tmp_path: Path) -> None:
    import subprocess

    image = tmp_path / "R1.png"
    audio = tmp_path / "R1.m4a"
    srt = tmp_path / "R1.srt"
    output = tmp_path / "R1.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=navy:s=108x192", "-frames:v", "1", str(image)],
        check=True,
    )
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=2.47", "-c:a", "aac", str(audio)],
        check=True,
    )
    srt.write_text("1\n00:00:00,000 --> 00:00:02,400\n謝謝大家。\n", encoding="utf-8")

    render_reels.render_reel_video(
        image_path=image, audio_path=audio, srt_path=srt, output_path=output,
        title="", intro="", preset="ultrafast", fps=1, duration=2.47,
    )

    audio_seconds = float(
        subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=duration",
             "-of", "csv=p=0", str(output)],
            check=True, capture_output=True, text=True,
        ).stdout
    )
    assert audio_seconds > 2.4  # was cut to 2.0 s: the last whole frame at 1 fps
