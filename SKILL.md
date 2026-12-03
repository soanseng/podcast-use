---
name: podcast-use
description: >
  Use when the user wants to edit a podcast, interview, monologue, or voice note:
  cleanup, shorten, pick takes, remove fillers/dead air, extract clips, or prepare
  publish-ready audio, subtitles, show notes, YouTube video, or reels from spoken-word
  recordings with transcript-driven cuts.
---

# Podcast Use

Conversation-driven **spoken-word editing assistant**.  
Core job: help the user cut better audio. Packaging (YouTube, reels, covers) is a second stage.

**Edit first. Package later.**

## When NOT to use

- Frame-accurate video / multi-cam film edit
- Full multi-track music production or complex sound design
- Publication-grade speaker attribution without human review
- Simple format conversion with no editorial decisions

## Hard rules

1. **Mode first.** Ask editing intent before cutting. Lock a mode before heavy work.
2. **Never cut mid-word.** Align cuts to word timestamps.
3. **Pad cut edges** (~30–150ms, default render pad 40ms) to avoid clipped consonants.
4. **Cache transcripts** in `edit/transcripts/`. Do not retranscribe unchanged files.
5. **Keep artifacts in `edit/`** next to the source audio.
6. **No fake diarization.** Groq Whisper has no reliable speaker labels. Multi-speaker edits are content-based only.
7. **No final render from an unapproved EDL.** Draft → user approve → `edl.approved.json` → render.
8. **Warn before destructive cuts** that harm meaning, jokes, emotion, or cadence. Propose a safer alternative.
9. **Glossary before final ASR** when names, brands, mixed language, or Taiwanese terms matter.
10. **Packaging is opt-in** unless mode is `publish` or the user asks.

## Modes

| Mode | User intent | Default outputs |
|------|-------------|-----------------|
| `cleanup` | remove fillers, dead air, slips | `final.mp3` |
| `shorten` | tighten length | `final.mp3` + cut rationale |
| `clip` | extract one or more clips | clip audio (+ srt optional) |
| `takes` | choose best of multiple takes | merged EDL + `final.mp3` |
| `review-only` | advise only | brief + suggestions, no EDL/render |
| `publish` | ship-ready package | audio + srt + video/reels/metadata |

If unclear, offer A/B/C choices rather than a long questionnaire.

Details: [references/modes.md](references/modes.md)

## Checkpoint workflow

```text
1. Inventory + lock mode → edit/STATUS.md
2. Glossary? (names / jargon)
3. Transcribe → pack → analyze
4. Content brief (short)
5. Cut proposal (safe / optional / risky)
6. User approve → write edl.draft.json
7. validate_edl → preview render
8. Revise from feedback
9. approve_edl → final render
10. Optional packaging (only if requested or mode=publish)
```

Update `edit/STATUS.md` after each phase.

### 1. Inventory

```bash
ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 /path/to/audio.wav
uv run helpers/init_status.py --edit-dir /path/to/edit
# Channel balance: voice must reach both ears (Zoom P4 / one-mic-into-stereo recordings fail this).
# A failing source at inventory is expected for one-mic recordings — the render folds it;
# the gate matters for deliverables (publishing QA).
uv run helpers/check_channels.py /path/to/audio.wav
```

`render_audio.py --channels auto` (default) folds the voice to identical L/R: a dead channel
(>20 dB below the other AND below −50 dBFS) is dropped, the live one is copied to both sides;
anything else stereo is averaged, so a quiet-but-real second mic survives. `brand_audio.py wrap`
refuses an imbalanced episode. Before any upload, run `check_channels.py` on every deliverable:
talk-only files (`final.mp3`, reels) must be ~0 dB L/R spread at the default 1 dB tolerance;
music-mixed ones (`final_branded.mp3`, `final.mp4`) pass with `--tolerance-db 3`. Listening
with only the right ear must carry the voice (EP211 shipped with voice only on the left;
single-ear and mono listeners heard nothing).

Ask: single vs multi speaker, target length, cleanup vs restructure, publish or not.

Default show is 析心事務所 (https://anatomind.com, host 陳璿丞醫師). Read
[references/show-profile.md](references/show-profile.md) first: glossary seeds, listen link,
header/footer, music credit, and the room-tone habit.

### 2. Transcribe + pack + analyze

```bash
uv run helpers/init_glossary.py --edit-dir /path/to/edit   # if needed
# local Taigi/zh-Hant ASR (LiteLLM proxy; needs LITELLM_MASTER_KEY in .env):
uv run helpers/transcribe_local.py /path/to/audio.wav --glossary /path/to/edit/glossary.txt
# or Groq Whisper:
uv run helpers/transcribe_groq.py /path/to/audio.wav
# optional high-accuracy Groq pass:
uv run helpers/transcribe_groq.py /path/to/audio.wav --glossary /path/to/edit/glossary.txt --model whisper-large-v3 --force

uv run helpers/pack_transcripts.py --edit-dir /path/to/edit
uv run helpers/analyze_audio.py /path/to/audio.wav --edit-dir /path/to/edit
```

Default model: `whisper-large-v3-turbo`. Use `whisper-large-v3` when accuracy matters more.

`transcribe_local.py` defaults to `breeze-asr-26-taigi` (override with `PODCAST_ASR_MODEL` or `--model`).
It requests `verbose_json` with `timestamp_granularities=["word","segment"]`, which this proxy honors
(verified: 344 words for a 90 s clip), and degrades the request only if the server rejects a parameter.
Inputs over 48 MiB are transcoded to 16 kHz mono mp3 before upload; word timestamps stay word-level.
`build_subtitles.py` requires `transcripts/<stem>.json['words']` to produce cues for a source;
`validate_edl.py` only warns and skips word-boundary checks when words are missing.

Cue breakpoints: start `punctuate_words_local.py` in the background right after transcription
(it is slow on the local model: 60 words took 86 s on 261105), so cues break on
punctuation with exact word timings (no interpolation). `build_subtitles.py` additionally breaks
at silence gaps (`--max-gap`, default 0.35 s) and a duration cap (`--max-cue-seconds`, default 3.5 s);
`--max-words` (default 24) is only the hard cap. CJK tokens are joined without spaces.



Primary reading surfaces:

- `edit/takes_packed.md`
- `edit/analysis/*_suggestions.md`

### 3. Propose cuts (required format)

```markdown
## Mode
cleanup

## Source
- file: episode.wav
- duration: 48m12s
- speakers: likely 2 (no reliable diarization)

## Strategy
1. ...
2. ...

## Estimated result
~48m → ~36–38m

## Cut tiers
- Safe: ...
- Optional: ...
- Risky: ...

## Risks
- ...

## Next
Approve A (safe) / B (safe+optional) / custom notes?
```

Do **not** write EDL until the user confirms a tier or gives notes.

Editing judgment: [references/editing-playbook.md](references/editing-playbook.md)

### 4. Build EDL

Write `edit/edl.draft.json`:

```json
[
  {
    "source": "episode",
    "start": 12.34,
    "end": 18.91,
    "reason": "Clean explanation without hesitation"
  }
]
```

Optional per-segment pads: `pad_in`, `pad_out` (seconds).

Optional per-segment ops (Audacity-style):

| Field | Effect |
|-------|--------|
| `pad_in` / `pad_out` | Extra seconds around the cut |
| `gain_db` | Segment gain, -60..30 |
| `fade_in` / `fade_out` | Fades in output seconds |
| `speed` | Tempo change, 0.25..4.0; subtitles are rescaled to match |
| `{"silence": <seconds>}` | Insert silence as its own segment item |

Whole-file remove mode (Audacity "delete selection" semantics):

```json
{"mode": "remove", "segments": [{"source": "episode", "start": 300.0, "end": 312.5}]}
```

`remove` keeps the complement of the listed ranges; everything else behaves the same.

```bash
uv run helpers/validate_edl.py --edit-dir /path/to/edit --edl /path/to/edit/edl.draft.json
uv run helpers/render_audio.py /path/to/audio.wav --edit-dir /path/to/edit --edl /path/to/edit/edl.draft.json --preview
```

After user accepts:

```bash
uv run helpers/approve_edl.py --edit-dir /path/to/edit
uv run helpers/render_audio.py /path/to/audio.wav --edit-dir /path/to/edit
```

EDL schema + validation: [references/edl.md](references/edl.md)

### 5. Final audio notes

Default spoken-word chain: denoise → level → HPF/LPF → EQ → compress → loudnorm → light denoise → limiter.

- Already mastered source → disable stages selectively (`--no-denoise`, etc.)
- Preview skips heavy processing and writes `edit/preview.mp3`
- Global edge pad: `--edge-pad-ms` (default 40)

#### Header / footer music

After the final render, wrap the talk with the header (voice intro over a music bed) and the footer
(music that enters under the closing talk, then swells and fades out):

```bash
uv run helpers/brand_audio.py wrap /path/to/edit/final.mp3   # → final_branded.mp3 + final_branded.json
```

- `PODCAST_HEADER` / `PODCAST_FOOTER` in `.env` give the default files; `--header` / `--footer` override.
- `--overlap` (default 6 s): the footer starts this long before the talk ends, ducked by `--bed-db` (-18), then swells over `--ramp`.
- Listen to the overlap: if the footer covers the closing words, lower `--overlap` or `--bed-db`.
- **The header shifts every timestamp.** Three timelines exist; never mix them:

  | Timeline | Used by | Shift |
  |---|---|---|
  | source (raw WAV) | transcript, EDL, `reels_plan.json` (reels cut the raw WAV) | — |
  | talk (`final.mp3`) | `final.srt` | EDL cuts (pre-roll removed, etc.) |
  | branded (`final_branded.mp3`, `final.mp4`) | `final_branded.srt`, `timestamps.txt`, YouTube chapters | talk + `header_seconds` |

  Build branded subtitles with `build_subtitles.py --branded` (reads `header_seconds` from
  `final_branded.json`, writes `final_branded.srt`). Chapters: branded = talk time + `header_seconds`;
  with only a leading pre-roll cut, branded = source − (pre-roll end − edge pad) + `header_seconds`.
  The first chapter is `00:00 片頭`. Check: first branded cue ≈ `header_seconds` + first word in talk time.
  The branded video must use `final_branded.srt`, never `final.srt`.
- Rebuild the assets only when the user asks:
  `brand_audio.py header --voice header.WAV --music "Jellyfish in Space.mp3" -o header_jellyfish.ogg` and
  `brand_audio.py footer --music "Jellyfish in Space.mp3" -o footer_jellyfish.ogg` (defaults: the 17.13 s closing phrase).
- Music needs attribution. Copy the line from `CREDITS.md` next to the music files into
  `show_notes.md` and `youtube_description.md`. Never invent a license.
- License gate: read the license in `CREDITS.md` before any release. The current theme
  ("Jellyfish in Space", Kevin MacLeod) is CC BY 4.0: voice-over/remix and audio-only feeds are
  allowed. Attribution must note the modification, and the composer asks for a voiced credit in
  podcasts (see `CREDITS.md`).

### 6. Packaging (second stage)

Only when mode is `publish` or user asks. Order:

1. Lock edit / final audio
2. Subtitles (`final.srt`)
3. Cover art (ask text-in-image + style first)
4. YouTube static video
5. Reels candidates → user pick → render; each reel also gets a caption (~100 字 post text, collected in `reels/captions.md`)
6. `show_notes.md`, `timestamps.txt`, `youtube_description.md`
7. Social posts: `facebook_post.md` (~2000 chars), `threads_post.md` (<=500 chars)

```bash
# word-level punctuation pass first (cues then break on punctuation, exact timings):
uv run helpers/punctuate_words_local.py /path/to/edit/transcripts/episode.json

uv run helpers/build_subtitles.py /path/to/audio.wav --edit-dir /path/to/edit --branded
# REQUIRED refine pass: fixes ASR wording AND adds punctuation inside each cue (keeps cue count + timing).
# Local proxy (40 cues ≈ 21 s; 1555 cues ≈ 15 min):
uv run helpers/refine_srt_local.py /path/to/edit/final_branded.srt --edit-dir /path/to/edit \
  --base-url http://100.102.183.27:4000/v1 --model qwen36-genesis --batch-size 40
# or Groq:
uv run helpers/build_subtitles.py /path/to/audio.wav --edit-dir /path/to/edit --branded --refine-groq
```

Never ship subtitles without punctuation: if the word-level pass is skipped, the refine pass must
still run. Spot-check the first cues: names from the glossary (e.g. 析心事務所, guest name) and
full-width ，。？ present. Prefer glossary terms; for zh-Hant projects prefer Traditional Chinese.
`final.srt` (talk only) has the same cues in the same order: copy the refined text across by cue
index instead of refining twice.

Details:

- [references/publishing.md](references/publishing.md)
- [references/images.md](references/images.md)

## Directory layout

```text
source_dir/
├── episode.wav
└── edit/
    ├── STATUS.md
    ├── transcripts/
    ├── analysis/
    ├── takes_packed.md
    ├── cut_proposal.md
    ├── edl.draft.json
    ├── edl.approved.json
    ├── edl.json              # alias of approved (compat)
    ├── glossary.txt
    ├── preview.mp3
    ├── final.mp3
    ├── final.srt
    ├── final.mp4
    ├── final_branded.mp3      # header + talk + footer (brand_audio.py wrap)
    ├── final_branded.json     # header offset, footer start
    ├── show_notes.md
    ├── timestamps.txt
    ├── youtube_description.md
    ├── facebook_post.md
    ├── threads_post.md
    ├── cover_prompt.md
    ├── podcast_cover_prompt.md
    ├── reels_plan.json
    └── reels/                 # <id>.m4a/.srt/.png/.mp4 + captions.md (~100 字 per reel)
```

## Common mistakes

- Starting cover/reels questions before the edit is locked
- Treating packed phrase boundaries as the only legal cut points (word-level is source of truth)
- Over-tightening into ad-read pacing
- Writing timestamps on source timeline instead of output timeline
- Confident speaker labels without diarization or manual review
- Final render from `edl.draft.json` without approval
- Inventing sponsor links / CTAs
- Branded audio without the music credit in show notes / description
- Uploading raw image-tool output (1024²/1536², RGBA) as podcast art: Apple needs a square
  1400–3000 px RGB image without alpha, or the episode shows no artwork. Export `podcast_cover.jpg` at 3000²
  per [references/images.md](references/images.md) (Apple artwork gate) and ffprobe it before upload.

## Red flags — stop and re-center

- Jumping to packaging during cleanup
- Cutting without a stated mode
- Silent EDL changes after user approval
- Mid-word cut points
- “Speaker A said…” presented as ground truth

## Helper index

| Helper | Purpose |
|--------|---------|
| `transcribe_groq.py` | ASR + word timestamps |
| `transcribe_local.py` | Taigi ASR via local LiteLLM proxy |
| `pack_transcripts.py` | Readable packed transcript |
| `analyze_audio.py` | Silence / filler / retake hints |
| `check_channels.py` | Per-channel RMS report; gate for L/R balance |
| `validate_edl.py` | Boundary + duration checks |
| `approve_edl.py` | draft → approved |
| `render_audio.py` | Preview/final audio from EDL |
| `brand_audio.py` | Header/footer music: build header + footer, wrap the final episode |
| `build_subtitles.py` | Output-timeline SRT |
| `refine_srt_groq.py` | Optional SRT wording pass (Groq) |
| `refine_srt_local.py` | Required SRT pass: ASR wording fixes + punctuation (local LiteLLM) |
| `punctuate_words_local.py` | Word-level punctuation pass for punctuation-aligned cues |
| `render_youtube_video.py` | Static-image MP4 |
| `generate_image.py` | Local cover/reel images |
| `generate_codex_image.py` | Cover/reel images via Codex CLI (ChatGPT login) |
| `init_deliverables.py` | Metadata skeletons |
| `init_glossary.py` / `init_status.py` | Session setup |

Run any helper with `--help` for flags. Prefer that over inventing options.

## Local model config

`.env` (gitignored, never commit) drives the local LiteLLM endpoint used by
`transcribe_local.py` and `refine_srt_local.py`:

| Key | Default | Purpose |
|-----|---------|---------|
| `LITELLM_BASE_URL` | `http://100.102.183.27:4000/v1` | Proxy endpoint |
| `LITELLM_MASTER_KEY` | — | Required proxy master key |
| `PODCAST_ASR_MODEL` | `breeze-asr-26-taigi` | Taigi ASR model |
| `PODCAST_REFINE_MODEL` | `qwen36-genesis` | Subtitle refinement model |
| `PODCAST_HEADER` / `PODCAST_FOOTER` | — | Header/footer music for `brand_audio.py wrap` |

Always call the proxy on `:4000` with the master key; the `:8001` api_base in the
model metadata is proxy-internal routing only.
