---
name: audio-meeting-notes
description: "Transcribe audio recordings of meetings and produce detailed structured meeting notes. Use this skill whenever the user uploads an audio file (mp3, m4a, wav, mp4, aac, flac, ogg, opus, webm) and asks to transcribe it, summarize it, get meeting notes, or any variant like 'notes from this', 'what was this meeting about', 'write this up'. Also trigger when the user references a previously uploaded audio file and asks for transcription or notes. Handles long recordings (hours) by chunking, uses Whisper for transcription, and produces both a timestamped transcript file and a formatted meeting notes markdown file following a consistent structure."
license: Proprietary
---

# Audio → Meeting Notes

## What this skill does

Given an uploaded audio file, produce two deliverables:

1. **Timestamped transcript** (raw machine transcription with `[mm:ss]` timestamps)
2. **Detailed meeting notes** (structured markdown — sections, action items table, key quotes)

Both go to `/mnt/user-data/outputs/` and are presented to the user via `present_files`.

## When to use this

The trigger is broad: any audio upload + any request to transcribe, summarize, "take notes," "write this up," or "what was this meeting about." Also trigger when the user references a previously uploaded audio (e.g., "can you do the same for this one?"). Don't wait for the exact phrase "meeting notes" — intent matters more than wording.

## High-level workflow

1. **Inspect the audio file** — confirm it exists, check duration
2. **Run the transcription script** — it handles chunking, Whisper loading, memory cleanup
3. **Read the generated transcript** — parse it for content
4. **Write structured meeting notes** — follow the template below
5. **Present files** — ship both the transcript and the notes to `/mnt/user-data/outputs/`

## Step 1 — Inspect

```bash
ls -la /mnt/user-data/uploads/
# Find the audio file
ffprobe -v quiet -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "<path>"
```

Short files (<10 min) are fast. Long files (>60 min) will take several minutes of transcription time — let the user know upfront with a short message like "this is a ~45 min recording, transcription will take a few minutes."

## Step 2 — Transcribe

Run the bundled script. It handles everything — dependency install, chunking, Whisper tiny model, memory cleanup, combining output:

```bash
python scripts/transcribe.py "<audio_file_path>" <output_dir>
```

Example:
```bash
mkdir -p /home/claude/transcription
python scripts/transcribe.py "/mnt/user-data/uploads/meeting.m4a" /home/claude/transcription
```

The script produces:
- `<output_dir>/transcript_timestamped.txt` — `[mm:ss] text` per line
- `<output_dir>/transcript_plain.txt` — plain text, no timestamps

**Important mechanics the script handles for you:**
- The container has a 4GB memory limit. The script uses Whisper `tiny` model (the larger `base`/`small` models crash the process). Do not swap models.
- Audio is split into 5-minute chunks. Each chunk is processed serially (not parallel — would OOM).
- The script calls itself recursively on chunk batches so a single invocation can't exceed the bash tool's time limit. If a run is interrupted, just re-run the same command — it skips already-completed chunks.
- For m4a/wav/mp4/etc., the script re-encodes to mp3 at 64kbps. For mp3 files, it copies the stream (fast).

If the script hits a timeout mid-run, re-run the same command — it resumes from the last completed chunk.

## Step 3 — Read the transcript

Use the `view` tool to read `transcript_timestamped.txt`. For long files, read it in chunks (lines 1–200, 200–400, etc.). Don't try to cat the whole thing — use `view` so line numbers are visible and you can cite timestamps if needed.

**What the transcript will look like:**
- Quality is OK but not great. The tiny model makes systematic errors:
  - Proper names get mangled (e.g., "Abhilash" → "Abelash" / "a blush", "Shubho" → "Shabu" / "show-bow", "Sayed" → "said"). If the user has mentioned names in context or a prior conversation, map the mangled versions to the real names when writing notes.
  - Hindi / Hinglish passages come out garbled but the surrounding English usually preserves meaning.
  - Screen-sharing / cross-talk sections can be incoherent — synthesize substance from context.
- Repeated phrases ("I don't know... I don't know...") at the start of chunks are Whisper hallucinations from silence — ignore them.
- A final chunk with 0 segments is trailing silence — harmless.

## Step 4 — Write the meeting notes

Use the template below. Adjust sections based on what the meeting actually covered — don't force empty sections, don't invent content the transcript doesn't support.

### Meeting notes template

```markdown
# <Meeting Title>
**Duration:** ~X minutes
**Participants:** <names if identifiable, otherwise leave as "participants from the recording">
**Focus:** <one-line summary>

---

## 1. <First major topic>

<Prose explanation. Use sub-bullets or sub-headings only when the topic genuinely has structure.>

---

## 2. <Second major topic>

...

---

## N. Action Items

| Owner | Action | Timeline |
|-------|--------|----------|
| ... | ... | ... |

---

## N+1. Key Quotes & Principles (optional)

- **"<memorable phrase>"** — <short context>
...

---

## N+2. Meeting Dynamics (optional, for strategic meetings)

<A short paragraph on who drove what, decision texture, what shifted. Skip for transactional meetings.>
```

### Content guidelines

- **Structure beats length.** A good meeting note is ~800–2000 words of synthesis, not a transcript rewrite. Collapse digressions. Expand on decisions.
- **Tables for action items.** Always. Owner + Action + Timeline columns.
- **Quote sparingly.** One quote per major point maximum. Memorable phrases only. Never quote 15+ consecutive words from the transcript — the transcript is noisy anyway, and the user gets more value from synthesis than literal quoting.
- **Include the why, not just the what.** If the transcript shows a decision reversing a previous position, say so. If something resolves a prior open question, flag it. The user often has context from previous meetings — surface the deltas.
- **Note what's missing.** If a meeting ends with no decision on something important, say so explicitly in an "Open Questions" section.
- **Use the user's terminology.** If the transcript uses "FCS", "ICP", "Trojan Horse" — these are the user's domain words. Keep them. Don't translate to generic business-speak.
- **Domain-specific numbers.** Keep currency units, percentages, and timelines exactly as stated. Don't round or approximate.

### Calibrating tone

Match the formality of the meeting. A board-level strategy review deserves precise, structured notes. An operational sync can be more conversational. When in doubt, err structured — the user is using these notes as a working artifact, not entertainment.

## Step 5 — Present the files

```
Save both files to /mnt/user-data/outputs/:
  - <slug>_transcript.md (the timestamped transcript)
  - <slug>_meeting_notes.md (the structured notes)

Call present_files with both paths.
```

Then write a short conversational wrap-up (2–4 paragraphs) that:
- Acknowledges transcription caveats briefly (tiny model, names may be mangled)
- Calls out the **1–2 most important** things that came out of the meeting — not a summary, a signal. What changed? What's new? What should the user pay attention to first?
- Ties to prior context if you have it (e.g., "this reverses the three-tier decision from the strategy review")

Don't over-explain the mechanics. The user uploaded audio; they want the notes. The wrap-up is a signal, not a recap.

## Edge cases

- **Very short audio (<2 min):** Skip chunking, transcribe in one pass. The script handles this automatically.
- **Silence / non-speech:** The script will produce an empty or near-empty transcript. Tell the user, don't fabricate notes.
- **Multiple speakers but no diarization:** The tiny model doesn't separate speakers. When writing notes, infer speaker roles from content (e.g., "the CEO said X" if context makes it clear) rather than attributing specific lines.
- **Non-English audio:** The script assumes English by default. If the user mentions the audio is in another language, edit `scripts/transcribe.py` to change the `language="en"` parameter (`"hi"` for Hindi, etc.). The tiny model has weaker non-English support — warn the user.
- **Second audio file in same conversation:** Just run the skill again. Use a different output slug to avoid overwriting. If the user uploaded audio that belongs to a series (e.g., "this happened before the last one"), place it in chronological context in the wrap-up.

## Anti-patterns

- **Don't use the `base`/`small`/`medium` Whisper models.** They OOM in this environment. Tiny is the only option; its quality trade-off is what it is.
- **Don't try to parallelize chunks.** The script intentionally processes them serially because Whisper loads the whole model into memory per process.
- **Don't skip the transcript file.** The user may want to fact-check specific claims — the timestamped transcript is their source of truth. Always ship it alongside the notes.
- **Don't attempt speaker diarization.** Whisper tiny can't do it, and bolting on pyannote or similar will blow the memory budget.
- **Don't load the transcript into context via `cat`.** For a 60-min meeting the transcript is ~50KB — use `view` with ranges instead so you can navigate it efficiently.
