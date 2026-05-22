import logging
from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from yt_transcribe.state import VideoEntry

log = logging.getLogger(__name__)


class DownloadFailed(Exception):
    pass


def download_audio(entry: VideoEntry, audio_dir: Path) -> Path:
    """Download audio-only for one video. Updates entry metadata in place.

    Returns the path to the downloaded audio file. Raises DownloadFailed on any error.
    """
    audio_dir.mkdir(parents=True, exist_ok=True)
    # Stable filename: <video_id>.<ext>. yt-dlp will fill in the actual ext.
    outtmpl = str(audio_dir / f"{entry.video_id}.%(ext)s")

    opts = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": outtmpl,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 3,
        "fragment_retries": 3,
        "ignoreerrors": False,
        # Don't pull the whole playlist when we hand it a single video URL.
        "noplaylist": True,
    }

    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(entry.url, download=True)
    except DownloadError as e:
        raise DownloadFailed(str(e)) from e
    except Exception as e:  # pragma: no cover - yt-dlp raises plenty of types
        raise DownloadFailed(f"{type(e).__name__}: {e}") from e

    if info is None:
        raise DownloadFailed("yt-dlp returned no info (private/blocked/deleted?)")

    # Fill in metadata we may not have had from extract_flat enumeration.
    entry.title = info.get("title") or entry.title
    entry.channel = info.get("channel") or info.get("uploader") or entry.channel
    entry.upload_date = info.get("upload_date") or entry.upload_date
    entry.duration = int(info.get("duration") or entry.duration or 0)

    # Locate the actual file on disk. yt-dlp gives us requested_downloads or filename.
    filepath: str | None = None
    requested = info.get("requested_downloads")
    if requested:
        filepath = requested[0].get("filepath") or requested[0].get("_filename")
    if not filepath:
        filepath = info.get("_filename") or info.get("filename")

    if not filepath or not Path(filepath).exists():
        # Fall back to scanning the directory for our video_id prefix.
        candidates = list(audio_dir.glob(f"{entry.video_id}.*"))
        if not candidates:
            raise DownloadFailed("download completed but audio file not found on disk")
        filepath = str(candidates[0])

    return Path(filepath)
