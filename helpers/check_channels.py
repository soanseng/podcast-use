from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

# A channel this far below the loudest one is treated as empty (mic recorded on one input only),
# but only if it is also near the digital noise floor: a quiet-but-real second mic is averaged
# in, never discarded.
DEAD_CHANNEL_GAP_DB = 20.0
DEAD_CHANNEL_FLOOR_DB = -50.0

_RMS_RE = re.compile(r"RMS level dB:\s*(-?inf|-?[\d.]+)")
_CHANNEL_RE = re.compile(r"Channel:\s*(\d+)")


def _parse_channel_levels(stderr: str) -> list[float]:
    """Last RMS value reported per channel index (astats summaries are Channel-scoped)."""
    per_channel: dict[int, float] = {}
    current: int | None = None
    for line in stderr.splitlines():
        channel_match = _CHANNEL_RE.search(line)
        if channel_match:
            current = int(channel_match.group(1)) - 1
            continue
        rms_match = _RMS_RE.search(line)
        if rms_match is not None and current is not None:
            per_channel[current] = float(rms_match.group(1))
    if not per_channel:
        raise RuntimeError("astats reported no channel levels")
    return [per_channel[index] for index in sorted(per_channel)]


def channel_levels(audio_path: Path) -> list[float]:
    """Whole-file RMS level (dBFS) per channel."""
    result = subprocess.run(
        [
            "ffmpeg", "-nostats", "-i", str(audio_path),
            "-af", "astats=measure_overall=none:measure_perchannel=RMS_level",
            "-f", "null", "-",
        ],
        check=True,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    return _parse_channel_levels(result.stderr)


def fold_filter(levels: list[float], *, layout: str = "stereo") -> str | None:
    """Filter that maps a stereo voice source to identical output channels.

    A channel is dead only when it is both >20 dB below the other and below the absolute noise
    floor; then the live channel is copied to both sides (averaging would only add the empty
    channel's noise and drop the voice 6 dB). Any other stereo pair is averaged, so a quiet but
    real second mic survives. Returns None for mono or multichannel sources (left as is).
    """
    if len(levels) != 2:
        return None

    def dead(loud: float, quiet: float) -> bool:
        return loud - quiet > DEAD_CHANNEL_GAP_DB and quiet < DEAD_CHANNEL_FLOOR_DB

    left, right = levels
    if layout == "mono":
        if dead(left, right):
            return "pan=mono|c0=c0"
        if dead(right, left):
            return "pan=mono|c0=c1"
        return "pan=mono|c0=0.5*c0+0.5*c1"
    if dead(left, right):
        return "pan=stereo|c0=c0|c1=c0"
    if dead(right, left):
        return "pan=stereo|c0=c1|c1=c1"
    return "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Report per-channel RMS; exit 1 when the L/R levels differ more than the tolerance"
    )
    parser.add_argument("audio", nargs="+", type=Path)
    parser.add_argument("--tolerance-db", type=float, default=1.0, help="Max L/R RMS difference (default: 1.0)")
    args = parser.parse_args()

    failed = False
    for path in args.audio:
        levels = channel_levels(path)
        spread = max(levels) - min(levels)
        ok = spread <= args.tolerance_db
        failed |= not ok
        shown = " / ".join(f"{level:.1f}" for level in levels)
        print(f"{'ok  ' if ok else 'FAIL'} {path}: RMS dB {shown} (spread {spread:.1f} dB)")
    if failed:
        sys.exit(
            "channel imbalance: one ear gets little or no voice. "
            "Re-render with render_audio.py (default --channels auto) and re-wrap."
        )


if __name__ == "__main__":
    main()
