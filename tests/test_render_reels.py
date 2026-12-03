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
