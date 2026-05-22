import logging
import re
from pathlib import Path
from typing import Any

from yt_transcribe.state import VideoEntry

log = logging.getLogger(__name__)

# Target paragraph length in seconds. Each paragraph starts when a new whisper segment
# arrives and the running paragraph duration has already exceeded MIN, OR the running
# duration has exceeded MAX (hard cap).
PARAGRAPH_MIN_SECONDS = 30
PARAGRAPH_MAX_SECONDS = 60

FILENAME_TITLE_MAX = 80


def sanitize_for_filename(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s)
    s = s.strip("-")
    return s


def transcript_filename(entry: VideoEntry) -> str:
    date_part = entry.upload_date or "unknown-date"
    title_part = sanitize_for_filename(entry.title)[:FILENAME_TITLE_MAX].strip("-")
    if not title_part:
        title_part = "untitled"
    return f"{date_part}_{title_part}_{entry.video_id}.md"


def _format_upload_date(yyyymmdd: str) -> str:
    if len(yyyymmdd) == 8 and yyyymmdd.isdigit():
        return f"{yyyymmdd[0:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"
    return yyyymmdd or ""


def _format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _format_mmss(seconds: float) -> str:
    total = int(seconds)
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def group_segments_into_paragraphs(
    segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Group whisper segments into ~30-60s paragraphs.

    Returns a list of {"start": float, "text": str}.
    """
    paragraphs: list[dict[str, Any]] = []
    if not segments:
        return paragraphs

    current_start = segments[0]["start"]
    current_texts: list[str] = []

    for seg in segments:
        elapsed = seg["end"] - current_start
        if current_texts and elapsed >= PARAGRAPH_MAX_SECONDS:
            paragraphs.append(
                {"start": current_start, "text": " ".join(current_texts).strip()}
            )
            current_start = seg["start"]
            current_texts = [seg["text"]]
            continue

        # Soft break: if we've crossed the minimum, this segment starts a new paragraph
        # only if the previous one already extended past the min threshold. To keep the
        # logic simple, we use a single rule: accumulate until MIN is reached, then close
        # at the next segment boundary.
        if (
            current_texts
            and (seg["start"] - current_start) >= PARAGRAPH_MIN_SECONDS
        ):
            paragraphs.append(
                {"start": current_start, "text": " ".join(current_texts).strip()}
            )
            current_start = seg["start"]
            current_texts = [seg["text"]]
            continue

        current_texts.append(seg["text"])

    if current_texts:
        paragraphs.append(
            {"start": current_start, "text": " ".join(current_texts).strip()}
        )
    return paragraphs


def render_markdown(entry: VideoEntry, transcript: dict[str, Any]) -> str:
    paragraphs = group_segments_into_paragraphs(transcript.get("segments", []))

    lines: list[str] = []
    lines.append("---")
    lines.append(f"title: {entry.title}")
    lines.append(f"url: {entry.url}")
    if entry.channel:
        lines.append(f"channel: {entry.channel}")
    lines.append(f"upload_date: {_format_upload_date(entry.upload_date)}")
    lines.append(f"duration: {_format_duration(entry.duration)}")
    lines.append("---")
    lines.append("")
    lines.append(f"# {entry.title}")
    lines.append("")

    if not paragraphs:
        # Fallback: at least emit the raw text so the file is not empty.
        text = (transcript.get("text") or "").strip()
        if text:
            lines.append(f"[00:00] {text}")
    else:
        for p in paragraphs:
            lines.append(f"[{_format_mmss(p['start'])}] {p['text']}")
            lines.append("")

    # Trim trailing blank lines, ensure exactly one terminal newline.
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"


def write_transcript(
    entry: VideoEntry, transcript: dict[str, Any], transcripts_dir: Path
) -> Path:
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    path = transcripts_dir / transcript_filename(entry)
    path.write_text(render_markdown(entry, transcript), encoding="utf-8")
    return path
