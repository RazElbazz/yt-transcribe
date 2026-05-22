from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    playlist_url: str
    out_dir: Path
    model: str
    language: str | None
    keep_audio: bool
    limit: int | None

    @property
    def audio_dir(self) -> Path:
        return self.out_dir / "audio"

    @property
    def transcripts_dir(self) -> Path:
        return self.out_dir / "transcripts"

    @property
    def manifest_path(self) -> Path:
        return self.out_dir / "manifest.json"

    def ensure_dirs(self) -> None:
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.transcripts_dir.mkdir(parents=True, exist_ok=True)
