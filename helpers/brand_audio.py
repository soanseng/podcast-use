from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from check_channels import channel_levels
from local_llm import get_setting
from render_audio import probe_duration

# Theme: "Jellyfish in Space" by Kevin MacLeod (incompetech.com). Footer default =
# the closing phrase: ~7 bars at 100 BPM ending on the natural ending.
BPM = 100.0
BAR = 4 * 60.0 / BPM
FOOTER_START = 370.11
FOOTER_END = 387.24
SAMPLE_RATE = 44100
LUFS = -16.0


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def db_to_gain(db: float) -> float:
    return 10 ** (db / 20.0)


def envelope_expr(points: list[tuple[float, float]]) -> str:
    """Piecewise-linear gain over time as an ffmpeg `volume` expression.

    points: (time_seconds, linear_gain), strictly increasing in time. Gain is held
    flat before the first and after the last point.
    """
    if not points:
        raise ValueError("envelope needs at least one point")
    for (t0, _), (t1, _) in zip(points, points[1:]):
        if t1 <= t0:
            raise ValueError(f"envelope times must increase: {t0} then {t1}")
    expr = f"{points[-1][1]:.6f}"
    for (t0, g0), (t1, g1) in reversed(list(zip(points, points[1:]))):
        slope = (g1 - g0) / (t1 - t0)
        segment = f"{g0:.6f}+({slope:.6f})*(t-{t0:.4f})"
        expr = f"if(lt(t,{t1:.4f}),{segment},{expr})"
    return f"if(lt(t,{points[0][0]:.4f}),{points[0][1]:.6f},{expr})"


def header_envelope(
    *, lead: float, voice: float, tail: float, bed_db: float, ramp: float
) -> list[tuple[float, float]]:
    """Music gain: full intro, ducked under the voice, swell after it."""
    bed = db_to_gain(bed_db)
    voice_in = lead
    voice_out = lead + voice
    return [
        (max(0.0, voice_in - ramp), 1.0),
        (voice_in, bed),
        (voice_out, bed),
        (voice_out + min(ramp, tail), 1.0),
    ]


def footer_envelope(*, overlap: float, bed_db: float, ramp: float) -> list[tuple[float, float]]:
    """Footer gain on its own timeline: bed under the closing talk, then full."""
    bed = db_to_gain(bed_db)
    if overlap <= 0:
        return [(0.0, 1.0)]
    return [(0.0, bed), (overlap, bed), (overlap + ramp, 1.0)]


def silence_trim_filter(threshold_db: float) -> str:
    trim = f"silenceremove=start_periods=1:start_threshold={threshold_db}dB:start_silence=0.05"
    return f"{trim},areverse,{trim},areverse"


def build_header(args: argparse.Namespace) -> None:
    voice = args.voice.resolve()
    music = args.music.resolve()
    output = args.output.resolve()
    with_tmp = output.with_suffix(".voice.tmp.wav")
    run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(voice),
            "-af", f"{silence_trim_filter(args.trim_db)},loudnorm=I={LUFS}:TP=-1.5",
            "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(with_tmp),
        ]
    )
    try:
        voice_seconds = probe_duration(with_tmp)
        if voice_seconds is None:
            sys.exit(f"cannot probe trimmed voice: {with_tmp}")
        total = args.lead + voice_seconds + args.tail
        envelope = header_envelope(
            lead=args.lead, voice=voice_seconds, tail=args.tail, bed_db=args.bed_db, ramp=args.ramp
        )
        delay_ms = int(round(args.lead * 1000))
        graph = (
            f"[1:a]atrim=start={args.music_start:.3f},asetpts=PTS-STARTPTS,"
            f"aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
            f"loudnorm=I={LUFS}:TP=-1.5,"
            f"volume='{envelope_expr(envelope)}':eval=frame,"
            f"atrim=duration={total:.3f},"
            f"afade=t=out:st={max(0.0, total - args.fade_out):.3f}:d={args.fade_out:.3f}[bed];"
            f"[0:a]adelay={delay_ms}|{delay_ms}[vox];"
            f"[bed][vox]amix=inputs=2:duration=first:normalize=0,"
            f"loudnorm=I={LUFS}:TP=-1.5,alimiter=limit=0.95:level=disabled[out]"
        )
        encode(["-i", str(with_tmp), "-i", str(music)], graph, output)
    finally:
        with_tmp.unlink(missing_ok=True)
    print(f"voice: {voice_seconds:.2f}s (trimmed) at {args.lead:.2f}s")
    print(f"header: {output} ({total:.2f}s)")


def build_footer(args: argparse.Namespace) -> None:
    music = args.music.resolve()
    output = args.output.resolve()
    length = args.end - args.start
    if length <= 0:
        sys.exit("--end must be after --start")
    if args.fade_in + args.fade_out > length:
        sys.exit("fades longer than the footer")
    graph = (
        f"[0:a]atrim=start={args.start:.3f}:end={args.end:.3f},asetpts=PTS-STARTPTS,"
        f"aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
        f"afade=t=in:st=0:d={args.fade_in:.3f},"
        f"afade=t=out:st={length - args.fade_out:.3f}:d={args.fade_out:.3f},"
        f"loudnorm=I={LUFS}:TP=-1.5[out]"
    )
    encode(["-i", str(music)], graph, output)
    print(f"footer: {output} ({length:.2f}s, {length / BAR:.1f} bars)")


def wrap_episode(args: argparse.Namespace) -> None:
    episode = args.episode.resolve()
    header = args.header.resolve() if args.header else None
    footer = args.footer.resolve() if args.footer else None
    if header is None and footer is None:
        sys.exit("give --header and/or --footer (or set PODCAST_HEADER / PODCAST_FOOTER)")
    output = (args.output or episode.with_name(f"{episode.stem}_branded.mp3")).resolve()

    talk_seconds = probe_duration(episode)
    if talk_seconds is None:
        sys.exit(f"cannot probe episode: {episode}")
    levels = channel_levels(episode)
    if len(levels) == 2 and max(levels) - min(levels) > 3.0:
        shown = "/".join(f"{level:.1f}" for level in levels)
        sys.exit(
            f"episode channels imbalanced (RMS dB {shown}): one ear gets little or no voice. "
            "Re-render the talk first (render_audio.py --channels auto, default)."
        )
    header_seconds = 0.0
    if header is not None:
        header_seconds = probe_duration(header) or 0.0
        if header_seconds <= 0:
            sys.exit(f"cannot probe header: {header}")
    footer_seconds = probe_duration(footer) if footer is not None else 0.0
    if footer is not None and not footer_seconds:
        sys.exit(f"cannot probe footer: {footer}")
    overlap = min(args.overlap, talk_seconds, footer_seconds or 0.0)

    inputs = ["-i", str(episode)]
    chains: list[str] = []
    labels = ["[talk]"]
    talk_delay = int(round(header_seconds * 1000))
    chains.append(
        f"[0:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
        f"adelay={talk_delay}|{talk_delay}[talk]"
    )
    index = 1
    if header is not None:
        inputs += ["-i", str(header)]
        chains.append(f"[{index}:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo[head]")
        labels.append("[head]")
        index += 1
    footer_at = header_seconds + talk_seconds - overlap
    if footer is not None:
        inputs += ["-i", str(footer)]
        envelope = footer_envelope(overlap=overlap, bed_db=args.bed_db, ramp=args.ramp)
        footer_delay = int(round(footer_at * 1000))
        chains.append(
            f"[{index}:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
            f"volume='{envelope_expr(envelope)}':eval=frame,"
            f"adelay={footer_delay}|{footer_delay}[foot]"
        )
        labels.append("[foot]")
    chains.append(
        f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,"
        f"alimiter=limit=0.95:level=disabled[out]"
    )
    encode(inputs, ";".join(chains), output)

    total = max(header_seconds + talk_seconds, footer_at + (footer_seconds or 0.0))
    report = {
        "episode": str(episode),
        "output": str(output),
        "header": str(header) if header else None,
        "footer": str(footer) if footer else None,
        "header_seconds": round(header_seconds, 3),
        "talk_seconds": round(talk_seconds, 3),
        "footer_start_seconds": round(footer_at, 3) if footer else None,
        "footer_overlap_seconds": round(overlap, 3) if footer else None,
        "total_seconds": round(total, 3),
    }
    report_path = output.with_suffix(".json")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"branded: {output} ({total:.2f}s)")
    print(f"subtitle/timestamp offset: {header_seconds:.3f}s (build_subtitles.py --offset-seconds)")
    print(f"report: {report_path}")


def encode(inputs: list[str], graph: str, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    ext = output.suffix.lower()
    if ext == ".mp3":
        codec = ["-c:a", "libmp3lame", "-q:a", "2"]
    elif ext == ".ogg":
        codec = ["-c:a", "libvorbis", "-q:a", "6"]
    elif ext == ".wav":
        codec = ["-c:a", "pcm_s16le"]
    else:
        sys.exit(f"unsupported output format: {output.suffix}")
    run(
        [
            "ffmpeg", "-y", "-v", "error", *inputs,
            "-filter_complex", graph, "-map", "[out]",
            "-ar", str(SAMPLE_RATE), *codec, str(output),
        ]
    )


def env_path(key: str) -> Path | None:
    value = (get_setting(key) or "").strip()
    return Path(value).expanduser() if value else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Build header/footer music and wrap an episode with them")
    sub = parser.add_subparsers(dest="command", required=True)

    header = sub.add_parser("header", help="Remix a spoken intro over a music bed")
    header.add_argument("--voice", type=Path, required=True, help="Spoken intro (e.g. header.WAV)")
    header.add_argument("--music", type=Path, required=True, help="Music bed (e.g. Jellyfish in Space.mp3)")
    header.add_argument("-o", "--output", type=Path, required=True, help=".ogg/.mp3/.wav")
    header.add_argument("--music-start", type=float, default=0.02, help="Skip leading silence in the music (s)")
    header.add_argument("--lead", type=float, default=BAR, help=f"Music-only intro before the voice (default: 1 bar = {BAR:.2f}s)")
    header.add_argument("--tail", type=float, default=BAR, help="Music after the voice, incl. fade-out")
    header.add_argument("--fade-out", type=float, default=2.0, help="Music fade-out at the end (s)")
    header.add_argument("--bed-db", type=float, default=-16.0, help="Music level under the voice (dB)")
    header.add_argument("--ramp", type=float, default=0.6, help="Duck/swell ramp length (s)")
    header.add_argument("--trim-db", type=float, default=-40.0, help="Voice edge-silence threshold (dB)")
    header.set_defaults(func=build_header)

    footer = sub.add_parser("footer", help="Cut a footer phrase from the music")
    footer.add_argument("--music", type=Path, required=True, help="Music source (e.g. Jellyfish in Space.mp3)")
    footer.add_argument("-o", "--output", type=Path, required=True, help=".ogg/.mp3/.wav")
    footer.add_argument("--start", type=float, default=FOOTER_START, help="Cut start in the music (s)")
    footer.add_argument("--end", type=float, default=FOOTER_END, help="Cut end in the music (s)")
    footer.add_argument("--fade-in", type=float, default=1.0)
    footer.add_argument("--fade-out", type=float, default=1.0)
    footer.set_defaults(func=build_footer)

    wrap = sub.add_parser("wrap", help="Header + episode + footer overlapping the closing talk")
    wrap.add_argument("episode", type=Path, help="Rendered episode (e.g. edit/final.mp3)")
    wrap.add_argument("--header", type=Path, default=env_path("PODCAST_HEADER"), help="Default: PODCAST_HEADER")
    wrap.add_argument("--footer", type=Path, default=env_path("PODCAST_FOOTER"), help="Default: PODCAST_FOOTER")
    wrap.add_argument("-o", "--output", type=Path, default=None, help="Default: <episode>_branded.mp3")
    wrap.add_argument("--overlap", type=float, default=6.0, help="Footer starts this many seconds before the talk ends")
    wrap.add_argument("--bed-db", type=float, default=-18.0, help="Footer level under the closing talk (dB)")
    wrap.add_argument("--ramp", type=float, default=1.0, help="Footer swell after the talk ends (s)")
    wrap.set_defaults(func=wrap_episode)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
