import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

log = logging.getLogger(__name__)

Status = Literal["pending", "downloaded", "transcribed", "failed"]


@dataclass
class VideoEntry:
    video_id: str
    url: str
    title: str
    channel: str = ""
    upload_date: str = ""  # YYYYMMDD as yt-dlp gives it
    duration: int = 0  # seconds
    status: Status = "pending"
    error: str = ""
    audio_path: str = ""
    transcript_path: str = ""
    last_attempt: str = ""

    def touch(self) -> None:
        self.last_attempt = datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Manifest:
    path: Path
    videos: dict[str, VideoEntry] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        if not path.exists():
            return cls(path=path, videos={})
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        videos = {vid: VideoEntry(**data) for vid, data in raw.get("videos", {}).items()}
        return cls(path=path, videos=videos)

    def save(self) -> None:
        payload = {
            "videos": {vid: asdict(entry) for vid, entry in self.videos.items()},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic write: tmp in same dir + os.replace.
        fd, tmp_path = tempfile.mkstemp(
            prefix=".manifest-", suffix=".json.tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def merge_new(self, discovered: list[VideoEntry]) -> int:
        """Insert previously unseen videos as pending. Existing entries untouched."""
        added = 0
        for entry in discovered:
            if entry.video_id in self.videos:
                # Refresh light metadata that may have changed, but never status.
                existing = self.videos[entry.video_id]
                existing.title = entry.title or existing.title
                existing.channel = entry.channel or existing.channel
                existing.upload_date = entry.upload_date or existing.upload_date
                existing.duration = entry.duration or existing.duration
                continue
            self.videos[entry.video_id] = entry
            added += 1
        return added

    def pending_or_failed(self) -> list[VideoEntry]:
        # Preserve insertion order so playlist order is roughly respected.
        return [
            v
            for v in self.videos.values()
            if v.status in ("pending", "downloaded", "failed")
        ]
