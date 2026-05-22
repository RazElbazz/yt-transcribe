import logging

from yt_dlp import YoutubeDL

from yt_transcribe.state import VideoEntry

log = logging.getLogger(__name__)


def enumerate_playlist(url: str) -> list[VideoEntry]:
    """Return a list of VideoEntry for every video in the playlist (metadata only)."""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
        "ignoreerrors": True,
    }
    log.info("enumerating playlist %s", url)
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if info is None:
        return []

    entries = info.get("entries") if "entries" in info else [info]
    if entries is None:
        return []

    out: list[VideoEntry] = []
    for raw in entries:
        if not raw:
            continue
        vid = raw.get("id")
        if not vid:
            continue
        # extract_flat does not always populate channel/upload_date/duration; that's fine,
        # downloader.py fills in what's missing from the per-video info dict.
        out.append(
            VideoEntry(
                video_id=vid,
                url=raw.get("url") or f"https://www.youtube.com/watch?v={vid}",
                title=raw.get("title") or vid,
                channel=raw.get("channel") or raw.get("uploader") or "",
                upload_date=raw.get("upload_date") or "",
                duration=int(raw.get("duration") or 0),
            )
        )
    log.info("playlist contains %d videos", len(out))
    return out
