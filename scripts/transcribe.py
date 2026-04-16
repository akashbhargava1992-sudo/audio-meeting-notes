#!/usr/bin/env python3
"""
transcribe.py — Audio transcription pipeline for the audio-meeting-notes skill.

Handles the whole pipeline:
  1. Verifies ffmpeg + whisper are available (installs whisper if missing)
  2. Splits audio into 5-minute chunks (re-encoding if needed)
  3. Runs Whisper tiny on each chunk (serially — parallel would OOM)
  4. Combines into timestamped + plain transcripts
  5. Is resumable — re-running skips already-completed chunks

Usage:
    python transcribe.py <audio_path> <output_dir> [--language en]

The script is designed to tolerate the bash tool's execution time limit:
if it gets killed mid-run, just re-run the same command and it picks up
from the last completed chunk.
"""

import argparse
import gc
import os
import subprocess
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message="FP16 is not supported on CPU")


CHUNK_SECONDS = 300  # 5 minutes. Longer chunks OOM more often and take longer per pass.
MODEL_NAME = "tiny"  # Do not change. base/small crash on 4GB memory limit.


def log(msg):
    print(msg, flush=True)


def ensure_whisper():
    """Install openai-whisper if it isn't importable."""
    try:
        import whisper  # noqa: F401
        return
    except ImportError:
        log("Installing openai-whisper (one-time setup)...")
        subprocess.run(
            ["pip", "install", "openai-whisper", "--break-system-packages", "--no-cache-dir", "-q"],
            check=True,
        )


def get_duration(audio_path):
    """Return duration in seconds via ffprobe."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "quiet",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def split_audio(audio_path, chunks_dir):
    """Split audio into 5-minute mp3 chunks. Re-encodes if not already mp3."""
    chunks_dir.mkdir(parents=True, exist_ok=True)

    # Skip splitting if chunks already exist and look complete
    existing = sorted(chunks_dir.glob("chunk_*.mp3"))
    if existing:
        log(f"Found {len(existing)} existing chunks — skipping split step.")
        return existing

    ext = audio_path.suffix.lower()
    if ext == ".mp3":
        # Fast path — just copy the audio stream
        codec_args = ["-c", "copy"]
    else:
        # Re-encode to mp3. 64kbps is plenty for speech.
        codec_args = ["-c:a", "libmp3lame", "-b:a", "64k"]

    log(f"Splitting audio into {CHUNK_SECONDS}-second chunks...")
    subprocess.run(
        [
            "ffmpeg", "-v", "error",
            "-i", str(audio_path),
            "-f", "segment",
            "-segment_time", str(CHUNK_SECONDS),
            *codec_args,
            str(chunks_dir / "chunk_%03d.mp3"),
            "-y",
        ],
        check=True,
    )
    chunks = sorted(chunks_dir.glob("chunk_*.mp3"))
    log(f"Created {len(chunks)} chunks.")
    return chunks


def transcribe_chunk(model, chunk_path, offset_seconds, seg_output, txt_output, language):
    """Transcribe a single chunk and write both segment-with-timestamps and plain-text outputs."""
    result = model.transcribe(str(chunk_path), language=language, verbose=False)

    with open(seg_output, "w") as f:
        for seg in result["segments"]:
            abs_s = seg["start"] + offset_seconds
            m, s = int(abs_s // 60), int(abs_s % 60)
            f.write(f"[{m:02d}:{s:02d}] {seg['text'].strip()}\n")

    with open(txt_output, "w") as f:
        f.write(result["text"])

    num_segments = len(result["segments"])
    del result
    gc.collect()
    return num_segments


def transcribe_all(chunks, work_dir, language):
    """Transcribe every chunk, skipping already-done ones. Resumable."""
    import whisper

    # Figure out which chunks still need transcribing
    pending = []
    for i, chunk in enumerate(chunks):
        seg_file = work_dir / f"seg_{i:03d}.txt"
        txt_file = work_dir / f"txt_{i:03d}.txt"
        if seg_file.exists() and txt_file.exists():
            continue
        pending.append((i, chunk))

    if not pending:
        log("All chunks already transcribed.")
        return

    log(f"Transcribing {len(pending)} chunk(s) (tiny model, CPU — expect ~30-90s per 5-min chunk)...")
    model = whisper.load_model(MODEL_NAME)

    for i, chunk in pending:
        offset = i * CHUNK_SECONDS
        seg_file = work_dir / f"seg_{i:03d}.txt"
        txt_file = work_dir / f"txt_{i:03d}.txt"
        log(f"  Chunk {i+1}/{len(chunks)}...")
        num_segs = transcribe_chunk(model, chunk, offset, seg_file, txt_file, language)
        log(f"    {num_segs} segments")


def combine_outputs(num_chunks, work_dir, output_dir):
    """Concatenate per-chunk files into the two final deliverables."""
    timestamped_path = output_dir / "transcript_timestamped.txt"
    plain_path = output_dir / "transcript_plain.txt"

    with open(timestamped_path, "w") as out:
        for i in range(num_chunks):
            seg_file = work_dir / f"seg_{i:03d}.txt"
            if seg_file.exists():
                out.write(seg_file.read_text())

    with open(plain_path, "w") as out:
        for i in range(num_chunks):
            txt_file = work_dir / f"txt_{i:03d}.txt"
            if txt_file.exists():
                out.write(txt_file.read_text())
                out.write("\n\n")

    return timestamped_path, plain_path


def main():
    parser = argparse.ArgumentParser(description="Transcribe an audio file with Whisper tiny.")
    parser.add_argument("audio_path", help="Path to the audio file to transcribe.")
    parser.add_argument("output_dir", help="Directory to write transcript files to.")
    parser.add_argument("--language", default="en",
                        help="Language code (default: en). Use 'hi' for Hindi, etc.")
    args = parser.parse_args()

    audio_path = Path(args.audio_path).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    if not audio_path.exists():
        log(f"ERROR: audio file not found: {audio_path}")
        sys.exit(1)

    try:
        duration = get_duration(audio_path)
        log(f"Audio: {audio_path.name}  |  Duration: {duration/60:.1f} minutes")
    except subprocess.CalledProcessError as e:
        log(f"ERROR: ffprobe failed — is this a valid audio file?  ({e})")
        sys.exit(1)

    ensure_whisper()

    chunks_dir = output_dir / "_chunks"
    work_dir = output_dir / "_work"
    work_dir.mkdir(exist_ok=True)

    chunks = split_audio(audio_path, chunks_dir)
    if not chunks:
        log("ERROR: no chunks produced. Is the audio file empty?")
        sys.exit(1)

    transcribe_all(chunks, work_dir, args.language)

    ts_path, plain_path = combine_outputs(len(chunks), work_dir, output_dir)
    log(f"\nDone.")
    log(f"  Timestamped transcript: {ts_path}")
    log(f"  Plain transcript:       {plain_path}")


if __name__ == "__main__":
    main()
