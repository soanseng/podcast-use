from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

import pytest

from brand_audio import wrap_episode
from check_channels import channel_levels, fold_filter
from edl_io import normalize_segment
from render_audio import render_segments

from check_channels import _parse_channel_levels, channel_levels, fold_filter

def _left_only_tone(path: Path, seconds: float) -> None:
    """Sine on the left channel only, right channel digital silence."""
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", f"sine=frequency=440:sample_rate=44100:duration={seconds}",
            "-af", "pan=stereo|c0=c0|c1=0.0*c0",
            str(path),
        ],
        check=True,
    )


def _balanced_tone(path: Path, seconds: float) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", f"sine=frequency=440:sample_rate=44100:duration={seconds}",
            "-ac", "2",
            str(path),
        ],
        check=True,
    )


def test_fold_filter_picks_live_channel() -> None:
    assert fold_filter([-30.0, -70.0]) == "pan=stereo|c0=c0|c1=c0"
    assert fold_filter([-70.0, -30.0]) == "pan=stereo|c0=c1|c1=c1"


def test_fold_filter_averages_balanced_channels() -> None:
    assert fold_filter([-20.0, -20.5]) == "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1"


def test_fold_filter_leaves_mono_source_alone() -> None:
    assert fold_filter([-20.0]) is None


def test_fold_filter_mono_layout() -> None:
    assert fold_filter([-30.0, -70.0], layout="mono") == "pan=mono|c0=c0"
    assert fold_filter([-70.0, -30.0], layout="mono") == "pan=mono|c0=c1"
    assert fold_filter([-20.0, -20.5], layout="mono") == "pan=mono|c0=0.5*c0+0.5*c1"


def test_render_left_only_source_gets_identical_channels(tmp_path: Path) -> None:
    source = tmp_path / "episode.wav"
    _left_only_tone(source, seconds=2.0)
    folds = {"episode": fold_filter(channel_levels(source))}
    assert folds["episode"] == "pan=stereo|c0=c0|c1=c0"

    segments = [normalize_segment({"source": "episode", "start": 0.0, "end": 1.0}, 0)]
    with tempfile.TemporaryDirectory() as tmp:
        part = render_segments(
            {"episode": source},
            Path(tmp),
            segments,
            edge_pad=0.0,
            sample_rate=44100,
            channels=2,
            folds=folds,
        )[0]
        levels = channel_levels(part)

    assert len(levels) == 2
    assert abs(levels[0] - levels[1]) < 1.0


def test_render_balanced_source_stays_balanced(tmp_path: Path) -> None:
    source = tmp_path / "episode.wav"
    _balanced_tone(source, seconds=2.0)
    folds = {"episode": fold_filter(channel_levels(source))}

    segments = [normalize_segment({"source": "episode", "start": 0.0, "end": 1.0}, 0)]
    with tempfile.TemporaryDirectory() as tmp:
        part = render_segments(
            {"episode": source},
            Path(tmp),
            segments,
            edge_pad=0.0,
            sample_rate=44100,
            channels=2,
            folds=folds,
        )[0]
        levels = channel_levels(part)

    assert abs(levels[0] - levels[1]) < 1.0


def test_wrap_refuses_imbalanced_episode(tmp_path: Path) -> None:
    episode = tmp_path / "final.wav"
    _left_only_tone(episode, seconds=2.0)
    footer = tmp_path / "footer.wav"
    _balanced_tone(footer, seconds=2.0)
    args = argparse.Namespace(
        episode=episode,
        header=None,
        footer=footer,
        output=None,
        overlap=6.0,
        bed_db=-18.0,
        ramp=1.0,
    )
    with pytest.raises(SystemExit, match="imbalanced"):
        wrap_episode(args)


def test_parse_channel_levels_takes_last_per_channel() -> None:
    stderr = "\n".join(
        [
            "Channel: 1",
            "RMS level dB: -30.000000",
            "Channel: 2",
            "RMS level dB: -70.000000",
            "Channel: 1",  # repeated summary: final accumulated value must win
            "RMS level dB: -31.500000",
            "Channel: 2",
            "RMS level dB: -69.000000",
        ]
    )
    assert _parse_channel_levels(stderr) == [-31.5, -69.0]


def test_parse_channel_levels_rejects_empty() -> None:
    with pytest.raises(RuntimeError, match="no channel levels"):
        _parse_channel_levels("no astats output here")


def test_channel_levels_one_value_per_channel(tmp_path: Path) -> None:
    balanced = tmp_path / "balanced.wav"
    _balanced_tone(balanced, seconds=90.0)
    levels = channel_levels(balanced)
    assert len(levels) == 2
    assert abs(levels[0] - levels[1]) < 0.1

    left_only = tmp_path / "left_only.wav"
    _left_only_tone(left_only, seconds=90.0)
    levels = channel_levels(left_only)
    assert len(levels) == 2
    assert levels[0] - levels[1] > 50  # digital silence on the right


def test_fold_filter_keeps_quiet_but_real_channel() -> None:
    # Gap > 20 dB but the quiet side is above the noise floor: a real second mic, average it.
    assert fold_filter([-33.0, -50.0]) == "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1"
    # Gap > 20 dB and below the floor: dead input, copy the live channel.
    assert fold_filter([-33.0, -76.0]) == "pan=stereo|c0=c0|c1=c0"


def test_channel_levels_reads_aac_container(tmp_path: Path) -> None:
    aac = tmp_path / "left_only.m4a"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", "sine=frequency=440:sample_rate=44100:duration=3.0",
            "-af", "pan=stereo|c0=c0|c1=0.0*c0",
            "-c:a", "aac", "-b:a", "128k",
            str(aac),
        ],
        check=True,
    )
    levels = channel_levels(aac)
    assert len(levels) == 2
    assert levels[0] - levels[1] > 40  # AAC noise floor is higher than digital silence
