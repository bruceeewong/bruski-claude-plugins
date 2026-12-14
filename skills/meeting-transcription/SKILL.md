---
name: meeting-transcription
description: Meeting Transcription Flow. Transcribe a meeting or call recording (Zoom folder, .m4a, .mp3, .wav, .mp4, .mov) locally with Whisper, save a timestamped transcript note into the Obsidian vault, and optionally write a structured meeting summary (纪要) that links back to it. Use whenever the user asks to transcribe, caption or summarize a recording, a Zoom/Teams/Meet meeting, a voice memo, an interview or a lecture, or points at a ~/Documents/Zoom/... folder, even if they don't say "Whisper" or "transcript".
---

# Meeting Transcription Flow

Recording → local Whisper → quality check → transcript note → (optional) summary note.

Everything runs on this machine. **Never upload the audio or transcript to an external transcription or LLM service**: meetings are private.

## Step 1: Locate the recording and the context

- Accept a file or a folder. For a Zoom folder (`~/Documents/Zoom/<date> <time> <topic>/`) the script picks the mixed `audioNNN.m4a`, falling back to the largest audio file, then the video.
- Quote paths: Zoom folder names contain spaces and apostrophes.
- Look for context that improves accuracy and the summary: a prep note for the meeting in the vault (search `20 Outputs/` and `00 Inbox/` for the person or company name), company research notes, earlier meetings with the same people.
- From that context, build a short **vocabulary prompt** of the proper nouns likely to be spoken: people, companies, products, protocols, standards (for example `Finch, Circle, x402, USDC, ERC-8004, MCP, Galxe`). Whisper gets these wrong most often. The prompt helps only a little (in testing it fixed some lines, but "x402" still came out as "S402" and "Galxe" as "Galaxy"), so still check the terms in Step 3. Keep it under ~40 words; a long prompt can make the model echo it.

## Step 2: Transcribe

```bash
bash <skill-dir>/scripts/run.sh "<file or folder>" \
  --out-dir "<scratchpad>/meeting-tx" --name transcript \
  --prompt "<vocabulary>" [--language zh|en] [--model turbo|large]
```

- `run.sh` creates a cached venv at `~/.cache/meeting-transcription/venv` on first use and installs `mlx-whisper` (Apple Silicon) or `faster-whisper` (elsewhere). It needs `ffmpeg` (`brew install ffmpeg`). The first run also downloads the model (~1.5 GB) from Hugging Face.
- Speed on an M-series Mac with `turbo`: about 2 minutes for a 34-minute meeting. Run recordings over ~30 minutes in the background and wait for the completion notice; don't poll.
- Default `turbo` (large-v3-turbo) handles Mandarin/English code-switching well. Use `--model large` only when turbo quality is poor; it is several times slower.
- Leave `--language` unset for mixed-language meetings; Whisper auto-detects. Set it if detection picks the wrong language.

Outputs in `--out-dir`: `transcript.json` (segments), `transcript.segments.txt` (one line per segment), `transcript.md` (paragraphs of ~60 s, one timestamp each), `transcript.report.json` (quality report, also printed).

## Step 3: Check quality before writing anything

Read the printed report and skim `transcript.segments.txt` at the start, middle and end.

- `warnings` empty → proceed.
- `max_consecutive_repeat ≥ 3` or `repeated_lines` present → Whisper looped. Look at the timestamps; rerun with `--model large`, or note the bad range in the transcript header.
- `gaps` → silence, or speech the model dropped. Note the ranges in the header.
- Transcript ends well before the duration → say so; don't pretend coverage is complete.
- Spot misheard terms (product names, numbers, acronyms). Do not silently "fix" the transcript text; list them in the header and in the summary's 待核实 / To verify section.

## Step 4: Save the transcript note

Write `00 Inbox/<YYYY-MM-DD> <Meeting Title> Transcript.md` in the vault (`/Users/bruski/workspace/obsidian/bruski_brain`), a raw capture for later triage. Use the meeting date from the folder name, not today's. Body:

```markdown
# <YYYY-MM-DD> <Meeting Title> Transcript

Auto-transcribed locally with Whisper <model> (<backend>). No speaker labels. <Known misheard terms, gaps or loops from Step 3.>
Source: `<path to recording>` (<duration>)

Related: [[<prep note>]]

---

<contents of transcript.md>
```

Don't add tags (inbox captures get them when processed). Don't copy the recording into the vault.

## Step 5: Summary (when asked, or offer it)

If the user asked for a summary, write it; otherwise offer one at the end. Read the **whole** transcript first, plus the prep note.

Save to `20 Outputs/Drafts/<Topic> 会议纪要 <YYYY-MM-DD>.md` (use an English name such as `<Topic> Meeting Notes <date>.md` when the meeting was in English). Write in the meeting's main language, matching the prep note. Structure:

```markdown
# <title>

## Summary
<3–5 sentences: who, what was pitched or decided, the headline numbers, what happens next.>

> 依据自动转写整理，没有说话人标注，专有名词可能有误（见文末"待核实"）。

## 要点 / Key points
<Grouped by topic in the order discussed. Use tables for comparisons such as markets, options or pricing.>

## 我方观点与回应 / Our points and their responses
<What the user's side raised and how the other side answered, including dodges.>

## 对照见面准备 / Against the prep note
<Only if a prep note exists: which prepared questions got answered, which are still open.>

## 后续 / Follow-ups
- [ ] <who sends what, next meeting, things to verify>

## 待核实 / To verify
<Names, numbers and terms the transcript may have wrong.>

## Source Notes
- [[<transcript note>]]
- [[<prep note>]]
- [[<other relevant blocks/components>]]
```

Rules for the summary:
- **Attribute claims.** Numbers and assertions made by the other side are their claims ("她自称 4 万 agent"), not facts. Flag where an answer dodged the question.
- No speaker labels exist, so infer who is speaking from content (a pitch vs. questions) and hedge when unsure. Use they/them for people whose pronouns you don't know.
- Link only to vault notes that exist; check with a filename search before adding a `[[link]]`.

## Step 6: Report

Tell the user, briefly: where the transcript and summary are, the language detected, the duration and runtime, quality warnings, the main misheard terms, and that there are no speaker labels. Mention the scratch outputs are temporary.

## Limits

- **No speaker diarization.** If the user needs who-said-what, Zoom's per-participant tracks ("Record a separate audio file for each participant" setting, saved under `Audio Record/`) can each be transcribed separately with this script and merged by timestamp.
- Overlapping speech and heavy accents lower accuracy; numbers and proper nouns are the weakest spots.
