# audio-meeting-notes

A [Claude Skill](https://www.anthropic.com/) that turns audio recordings into structured meeting notes.

Upload an audio file, ask for notes, and Claude will transcribe the recording and produce two deliverables:

- **A timestamped transcript** — raw machine transcription with `[mm:ss]` markers
- **Structured meeting notes** — markdown with numbered sections, an action items table, key quotes, and a meeting dynamics paragraph

## Install

1. Download [`audio-meeting-notes.skill`](./audio-meeting-notes.skill)
2. Open Claude → Settings → Skills
3. Upload the `.skill` file

Once installed, the skill triggers automatically whenever you upload an audio file and ask for transcription, notes, or a summary. You don't need to invoke it by name.

## What it does

The pipeline:

1. **Detects audio duration** via `ffprobe` — sets expectations for long recordings
2. **Splits into 5-minute chunks** — re-encoding to mp3 at 64kbps if needed
3. **Transcribes each chunk serially** with Whisper `tiny` on CPU
4. **Combines into timestamped + plain transcripts**
5. **Writes structured meeting notes** following a consistent template

The whole pipeline is **resumable** — if it hits a timeout mid-run, re-running picks up from the last completed chunk.

## Supported audio formats

`mp3`, `m4a`, `wav`, `mp4`, `aac`, `flac`, `ogg`, `opus`, `webm` — anything ffmpeg can read.

## Design choices worth knowing

- **Locked to Whisper `tiny`.** The larger models (`base`, `small`, `medium`) OOM in Claude's 4GB-memory sandbox. The quality trade-off is real — proper names get mangled, Hindi/Hinglish passages come out garbled — and the skill warns the user about this up front.
- **Serial chunk processing.** Parallelizing chunks would OOM (Whisper loads the full model per process).
- **English by default.** Pass `--language hi` to the script for Hindi, etc. Non-English quality drops further on the tiny model.
- **Speaker diarization is not included.** Whisper tiny can't do it, and bolting on `pyannote` blows the memory budget.

## Build the `.skill` file yourself

If you'd rather build the `.skill` from source (e.g. after editing `SKILL.md`):

```bash
# From within Claude's skill-creator environment:
python -m scripts.package_skill <path-to-this-repo>
```

This validates the skill structure and produces `audio-meeting-notes.skill` in your working directory.

## Repository layout

```
audio-meeting-notes/
├── SKILL.md                    # Skill spec (triggering rules, workflow, template)
├── scripts/
│   └── transcribe.py           # The transcription pipeline
├── audio-meeting-notes.skill   # Pre-built, ready to install
└── README.md
```

## Customizing the meeting notes template

The notes template lives in [`SKILL.md`](./SKILL.md) under "Step 4 — Write the meeting notes." The current template is calibrated for strategic/operational meetings — sections, action items table, key quotes, meeting dynamics paragraph.

If you record different kinds of meetings (1:1s, customer calls, standups, lectures), edit the template section to match the shape you want, then rebuild the `.skill` file.

## License

MIT — see [LICENSE](./LICENSE).
