# Publishing package

Use only in `publish` mode or when the user explicitly asks for upload assets.

## Default deliverables

- `final.mp3`
- `final.srt`
- `final.mp4` (static cover + audio)
- `reels/` (if requested): each reel's clip plus `captions.md` (~100 字 caption per reel)
- `show_notes.md`
- `timestamps.txt`
- `youtube_description.md`
- `facebook_post.md` (~2000 chars, on request)
- `threads_post.md` (<=500 chars, on request)

## Order

1. Lock edit (`edl.approved.json`) and render final audio
2. Wrap with header/footer music when the show uses it (`brand_audio.py wrap`)
3. Build subtitles (`--offset-seconds` = header length when wrapped)
4. Cover art (YouTube 16:9; podcast 1:1 optional)
5. YouTube video
6. Reel candidates → user selection → render
7. Metadata files
8. Social posts: `facebook_post.md` (~2000 chars), `threads_post.md` (<=500 chars)

## Header / footer music

```bash
uv run helpers/brand_audio.py wrap /path/to/edit/final.mp3
# subtitles + video on the branded timeline:
uv run helpers/build_subtitles.py /path/to/audio.wav --edit-dir /path/to/edit --branded
# → final_branded.srt, shifted by header_seconds from final_branded.json
uv run helpers/render_youtube_video.py /path/to/audio.wav --edit-dir /path/to/edit \
  --image /path/to/edit/cover.png \
  --audio-input /path/to/edit/final_branded.mp3 --subtitles /path/to/edit/final_branded.srt
```

`final.srt` matches `final.mp3` (talk only). `final_branded.srt` matches `final_branded.mp3` and
`final.mp4`. `timestamps.txt` and YouTube chapters use the branded timeline (talk time +
`header_seconds`), starting with `00:00 片頭`.

Music credit is required in `show_notes.md` and `youtube_description.md`. Copy it from the
`CREDITS.md` next to the music files. Current theme: "Jellyfish in Space" by Kevin MacLeod
(incompetech.com), CC BY 4.0 — allows voice-over remix and audio-only feeds; the credit must note
the modification. For audio-only episodes the composer asks for a voiced credit (wording in
`CREDITS.md`). Spotify may false-flag incompetech tracks; dispute via "I have a license" with
licensor "Kelvin Ruijters t/as Frequency".

## Subtitles

```bash
uv run helpers/build_subtitles.py /path/to/audio.wav --edit-dir /path/to/edit
# local refinement (LiteLLM, qwen36-genesis):
uv run helpers/build_subtitles.py /path/to/audio.wav --edit-dir /path/to/edit --refine-local
# Groq refinement:
uv run helpers/build_subtitles.py /path/to/audio.wav --edit-dir /path/to/edit --refine-groq
```

Refinement rules:

- Keep cue count and timestamps unchanged
- Fix wording and always add punctuation (zh-Hant full-width ，。？！、；：); refine is required, not optional
- Local proxy: pass `--base-url http://100.102.183.27:4000/v1` explicitly (`.env` is not shell-exported, and `PODCAST_REFINE_BASE_URL` may point to a cloud provider). Local URLs use `LITELLM_MASTER_KEY`, thinking off, no cloud reasoning setting
- Prefer glossary spellings
- zh-Hant projects: prefer Traditional Chinese
- If uncertain, leave original text
- When most cues of a batch no longer resemble their source (under 50% similar, punctuation
  ignored), the model replaced the batch with unrelated lines from the reference context: those cues
  keep their original text. A lone full-cue fix (e.g. 月至初滿 → 悅知出版) still goes through, as can
  a lone replaced cue, so spot-check cues whose wording changed completely.

Optional standalone refine:

```bash
uv run helpers/refine_srt_local.py /path/to/edit/final.srt --edit-dir /path/to/edit
uv run helpers/refine_srt_groq.py /path/to/edit/final.srt --edit-dir /path/to/edit
```

Default models: local `qwen36-genesis` (`PODCAST_REFINE_MODEL`); Groq `qwen/qwen3-32b` with fallback `openai/gpt-oss-120b`.

`refine_srt_local.py` sends `chat_template_kwargs.enable_thinking=false` by default (`--thinking` to allow
reasoning) because qwen36-genesis otherwise spends its budget on `reasoning_content` and returns empty
`content`. `response_format=json_object` is off by default (`--json-mode` to enable); both settings degrade
automatically if the provider rejects them. Batch size auto-scales with episode length (80 cues per
request, or 160 above ~700 cues) unless `--batch-size` is set explicitly; truncated completions are
retried with a doubled budget.

Cue breakpoints: run `punctuate_words_local.py` on the transcript before `build_subtitles.py` — the
model appends punctuation at the word level (strict same-count/same-order contract), so cues break on
punctuation with exact word timestamps. `build_subtitles.py` also breaks at silence gaps
(`--max-gap`, default 0.35 s) and a duration cap (`--max-cue-seconds`, default 3.5 s); CJK tokens
are joined without spaces.

Cloud providers (commandcode etc.): thinking models reason on every request, and reasoning tokens grow
faster than the batch does — raising `--batch-words` to 600 measured 4x the latency for 1.5x the marks,
and 1200 words overflowed the completion budget outright. Keep batches at 300 and raise `--concurrency`
instead (default 4 in-flight calls; 4 batches measured 1.4x faster under heavy provider throttling,
3.5x when the provider is lightly loaded — it throttles per account, so the gain is bounded). Some models cannot
disable thinking at all (`z-ai/glm-5.3-flash` rejects both `none` and `off`); a rejected
`reasoning_effort` falls back to the cheapest effort the provider accepts rather than being dropped —
dropping it makes the model think and burn the whole budget on reasoning.

## Metadata guidance

### `show_notes.md`

- 1–2 paragraph summary
- key topics
- notable quotes / takeaways
- resources with placeholders if unknown

### `timestamps.txt`

- Output timeline, not source timeline
- Format: `00:00 Topic`
- Branded audio: add the header length to every entry

### `youtube_description.md`

1. Hook (first 1–2 lines must stand alone)
2. Short summary
3. Timestamps
4. Links / CTAs (placeholders OK; do not invent)
5. Music credit when the audio is branded

### `facebook_post.md`

- ~2000 characters (1800-2200), episode language
- First line must stand alone in feed preview
- Story-first: one thread of argument from the episode, not a summary dump
- 3-5 takeaways (timestamps optional), ends with one audience question + listen link placeholder
- No fabricated quotes

### `threads_post.md`

- <=500 characters including spaces, hashtags, and link — count the draft text only
- One idea only: the strongest hook from the episode
- 1-3 hashtags max; link placeholder at the end
- X free tier caps at 280 characters: keep a trimmed variant if the same post targets X

```bash
uv run helpers/init_deliverables.py /path/to/audio.wav --edit-dir /path/to/edit
```

## YouTube video

```bash
uv run helpers/render_youtube_video.py /path/to/audio.wav \
  --edit-dir /path/to/edit \
  --image /path/to/edit/cover.png \
  --burn-subtitles
```

## Reels

1. Ask how many (usually 3–5)
2. Propose 5–8 candidate segments with hooks
3. User picks
4. Confirm vertical 9:16, style, text-in-image preference
5. Write each reel's `caption`: ~100 characters (80–130) of post text in the episode language
6. Fill `reels_plan.json` and render

```bash
uv run helpers/init_reels_plan.py --edit-dir /path/to/edit
uv run helpers/render_reels.py /path/to/audio.wav --edit-dir /path/to/edit --generate-images
```

Each reel should usually be 30–60s, one idea, strong opening hook, with subtitles.

Reels cut the source timeline (raw WAV + its transcript). `render_reels.py` runs each clip through
the same spoken-word chain as `final.mp3`, folds it to identical L/R, and adds short edge fades, so
clips land near −16 LUFS even from a quiet one-mic recording. Pass `--no-process` only when the
source audio is already processed. Video defaults to 25 fps: the reel keeps its full audio.
Pick clip ends in a pause; when the next sentence follows without one, end right after the last
syllable (the fade covers the join) and listen to it.

Caption (`caption` in `reels_plan.json`, collected in `reels/captions.md`):

- ~100 characters, one idea: the reel's hook in plain words + why it matters + listen link placeholder
- Only claims the clip actually makes; no fabricated quotes
- 1–2 hashtags at most
- `render_reels.py` refuses a plan with an empty caption and warns outside 80–130 characters

## QA before “done”

- [ ] Approved EDL used for final audio
- [ ] Preview or final listened for clipped words
- [ ] Duration matches expectation
- [ ] Subtitles readable; glossary names correct
- [ ] Timestamps are output-relative
- [ ] No fabricated speaker labels or links
- [ ] Music credit present when header/footer music is used
- [ ] `uv run helpers/check_channels.py edit/final.mp3 reels/*.m4a reels/*.mp4` passes at the
      default 1 dB tolerance (talk-only, folded to identical L/R).
- [ ] `uv run helpers/check_channels.py edit/final_branded.mp3 edit/final.mp4 --tolerance-db 3`
      passes (music-mixed outputs whose stereo beds can differ slightly by design).
      Right ear alone must carry the voice. EP211 shipped with voice on the left only —
      single-ear and mono listeners heard nothing. Fix: re-render with
      `render_audio.py --channels auto` (default), re-wrap, re-check.
