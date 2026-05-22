# yt-transcribe

A small CLI that downloads a YouTube playlist's audio and transcribes each video locally with
[faster-whisper](https://github.com/SYSTRAN/faster-whisper). Output is one markdown file per video,
shaped for upload into a Claude project knowledge base.

Local only — no cloud Whisper APIs, no LLM post-processing, no summarization. Raw transcripts.

## Install

With [`uv`](https://docs.astral.sh/uv/) (recommended):

```bash
cd yt-transcribe
uv sync
```

Or with pip:

```bash
cd yt-transcribe
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

This installs the cuBLAS + cuDNN userspace runtime as pip wheels — no system-wide
CUDA toolkit is needed, but you do need a working NVIDIA driver. If `nvidia-smi`
errors with "Driver/library version mismatch", reboot first (your driver was probably
just updated by `apt`).

You also need `ffmpeg` installed and on `PATH` (yt-dlp uses it to extract audio).

## Usage

```bash
uv run python -m yt_transcribe <playlist_url> [--out DIR] [--model large-v3-turbo] [--language en] [--keep-audio] [--limit N]
```

Example:

```bash
uv run python -m yt_transcribe "https://www.youtube.com/playlist?list=..." --limit 2
```

### Arguments

| Flag           | Default            | Meaning                                                                 |
|----------------|--------------------|-------------------------------------------------------------------------|
| `playlist_url` | (required)         | YouTube playlist URL (a single-video URL also works).                   |
| `--out`        | `./output`         | Output directory. Audio + transcripts + `manifest.json` live here.      |
| `--model`      | `large-v3-turbo`   | Whisper model: `tiny`, `base`, `small`, `medium`, `large-v3`, `large-v3-turbo`, etc. |
| `--language`   | `en`               | Force language code. Pass empty string to autodetect.                   |
| `--keep-audio` | off                | Keep `.m4a` files after a successful transcribe (default: delete).      |
| `--limit`      | unlimited          | Process at most N pending videos this run (useful for smoke tests).     |

Inference always runs on CUDA with `float16` — matches the proven configuration from
[`../transcribe_all.py`](../transcribe_all.py).

### Model size guidance

VRAM and speed scale with the model. On a 3060 Ti (8 GB) `large-v3-turbo` is the sweet
spot for English course content.

| Model              | VRAM (float16) | Notes                                                              |
|--------------------|----------------|--------------------------------------------------------------------|
| `tiny`             | ~0.5 GB        | Fast, error-prone — fine for clean speech.                         |
| `base`             | ~0.8 GB        | Good default for smoke tests.                                      |
| `small`            | ~1.5 GB        | Decent quality for English podcasts and lectures.                  |
| `medium`           | ~2.5 GB        | Solid quality, ~5x real-time on a 3060 Ti.                         |
| `large-v3-turbo`   | ~3 GB          | **Recommended.** Distilled large, near-large quality, ~3–4x faster than `large-v3`. |
| `large-v3`         | ~5 GB          | Best quality; slowest.                                             |

## Output

```
output/
├── manifest.json                       # one entry per video, status tracked here
├── audio/                              # raw .m4a downloads (deleted after success unless --keep-audio)
└── transcripts/
    └── 20240914_some-talk-title_dQw4w9WgXcQ.md
```

Each markdown file has minimal front-matter and timestamped paragraphs, e.g.:

```markdown
---
title: How the thing works
url: https://www.youtube.com/watch?v=dQw4w9WgXcQ
channel: Someone
upload_date: 2024-09-14
duration: 00:42:11
---

# How the thing works

[00:00] Welcome back to the channel...
[00:34] Today we're going to look at...
```

Drop this directory's `transcripts/` straight into a Claude project knowledge base.

## Resumability

State lives in `output/manifest.json`. Each video moves through
`pending → downloaded → transcribed`, or `failed` with an error message. Re-running the same
command picks up where it left off:

- already-`transcribed` videos are skipped
- `failed` videos are retried
- new videos added to the playlist between runs get appended as `pending`
- videos removed from the playlist are left untouched in the manifest

You can Ctrl-C at any time; the manifest is written atomically after each state transition.

## What this tool deliberately does not do

- No summarization or LLM rewriting — raw Whisper output only
- No cloud Whisper APIs
- No speaker diarization
- No parallel transcription (serial keeps it simple and GPU/CPU is the bottleneck anyway)
- No web UI, no FastAPI, no database
