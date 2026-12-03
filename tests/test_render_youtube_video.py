from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def _seconds(path: Path, entry: str, stream: str | None = None) -> float:
    cmd = ["ffprobe", "-v", "error"]
    if stream:
        cmd += ["-select_streams", stream]
    cmd += ["-show_entries", entry, "-of", "csv=p=0", str(path)]
    return float(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip())


def test_video_ends_with_its_audio(tmp_path: Path) -> None:
    image = tmp_path / "cover.png"
    audio = tmp_path / "final.mp3"
    output = tmp_path / "final.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=navy:s=192x108", "-frames:v", "1", str(image)],
        check=True,
    )
    subprocess.run(
        # 60 s is long enough to reproduce the old -shortest overshoot (68 s of video).
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=60", "-b:a", "64k", str(audio)],
        check=True,
    )
    helper = Path(__file__).resolve().parents[1] / "helpers" / "render_youtube_video.py"

    subprocess.run(
        [sys.executable, str(helper), str(audio), "--image", str(image), "--audio-input", str(audio), "-o", str(output)],
        check=True,
        capture_output=True,
    )

    expected = _seconds(audio, "format=duration")
    # neither a still-image tail past the audio nor audio cut back to a whole frame
    assert abs(_seconds(output, "format=duration") - expected) < 0.1
    assert abs(_seconds(output, "stream=duration", "a") - expected) < 0.1
    # the still image may stop up to one frame (1 s at the default 1 fps) before the audio
    assert -1.0 <= _seconds(output, "stream=duration", "v") - expected <= 0.1
