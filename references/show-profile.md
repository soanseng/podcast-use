# Show profile: 析心事務所 (Anatomind)

Defaults for this show. Use them for glossary, subtitles, show notes, descriptions, and posts.
Confirm per-episode facts (guest, location, introducer) from the episode's own info file.

| Field | Value |
|---|---|
| Show name | 析心事務所 (ASR often hears 「西心事務所」 — always correct it) |
| Website / listen link | https://anatomind.com |
| Host | 陳璿丞 醫師 |
| Host clinic | 文心樂丞診所 (usual recording location) |
| Language | zh-TW (Traditional Chinese), occasional Taiwanese |
| Header / footer | `PODCAST_HEADER` / `PODCAST_FOOTER` in `.env` (current: `~/cloud/audacity/header_footer/header_jellyfish.ogg`, `footer_jellyfish.ogg`) |
| Music credit | `Music: "Jellyfish in Space" Kevin MacLeod (incompetech.com) — CC BY 4.0` (full line + voiced-credit wording in `CREDITS.md` next to the music; CC BY 4.0 allows voice-over remix and audio-only feeds) |

## Glossary seeds

Add these to every episode's `glossary.txt`:

```text
析心事務所
anatomind.com
陳璿丞
陳璿丞醫師
文心樂丞診所
```

## Deliverable defaults

- Listen-link placeholder → `https://anatomind.com` (Threads / X: `anatomind.com`).
- Show notes "來賓與主持" block includes `節目：析心事務所｜https://anatomind.com`.
- Recording habit: the host leaves a few seconds of room tone at the start on purpose. Cut it,
  but snap the cut to the first word — the stated length can be longer than the real gap
  (261105: said 10 s, speech began at 6.0 s).
- Every published episode has the header, so the published timeline is the **branded** one:
  subtitles = `final_branded.srt` (`build_subtitles.py --branded`), chapters/timestamps = talk
  time + `header_seconds`, first chapter `00:00 片頭` (261105: header 15.3 s, chapters = source + 9.87 s).
