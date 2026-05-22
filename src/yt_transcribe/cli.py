import argparse
import logging
import sys
from pathlib import Path

from yt_transcribe.config import Config
from yt_transcribe.downloader import DownloadFailed, download_audio
from yt_transcribe.playlist import enumerate_playlist
from yt_transcribe.state import Manifest, VideoEntry
from yt_transcribe.transcriber import Transcriber, TranscriptionFailed
from yt_transcribe.writer import write_transcript

log = logging.getLogger("yt_transcribe")

LONG_VIDEO_WARNING_SECONDS = 2 * 60 * 60  # 2 hours


def parse_args(argv: list[str] | None = None) -> Config:
    p = argparse.ArgumentParser(
        prog="yt_transcribe",
        description="Download a YouTube playlist and transcribe each video locally.",
    )
    p.add_argument("playlist_url", help="YouTube playlist (or single video) URL")
    p.add_argument(
        "--out",
        type=Path,
        default=Path("./output"),
        help="Output directory (default: ./output)",
    )
    p.add_argument(
        "--model",
        default="large-v3-turbo",
        help="faster-whisper model size (default: large-v3-turbo). e.g. tiny, base, small, medium, large-v3, large-v3-turbo",
    )
    p.add_argument(
        "--language",
        default="en",
        help="Language code (default: en). Pass empty string '' to autodetect.",
    )
    p.add_argument(
        "--keep-audio",
        action="store_true",
        help="Keep downloaded audio after successful transcription (default: delete).",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process at most N pending/failed videos this run.",
    )
    args = p.parse_args(argv)

    return Config(
        playlist_url=args.playlist_url,
        out_dir=args.out,
        model=args.model,
        language=args.language if args.language else None,
        keep_audio=args.keep_audio,
        limit=args.limit,
    )


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )


def _save(manifest: Manifest, entry: VideoEntry) -> None:
    entry.touch()
    manifest.save()


def _ensure_audio_path(entry: VideoEntry, audio_dir: Path) -> Path | None:
    if not entry.audio_path:
        return None
    p = Path(entry.audio_path)
    if p.exists():
        return p
    # Audio path recorded but file missing (e.g. user wiped it). Scan by id.
    candidates = list(audio_dir.glob(f"{entry.video_id}.*"))
    return candidates[0] if candidates else None


def process_video(
    entry: VideoEntry,
    cfg: Config,
    manifest: Manifest,
    transcriber: Transcriber,
) -> None:
    # 1. Download if needed.
    if entry.status in ("pending", "failed") or not _ensure_audio_path(
        entry, cfg.audio_dir
    ):
        log.info("download start: %s (%s)", entry.video_id, entry.title)
        try:
            audio_path = download_audio(entry, cfg.audio_dir)
        except DownloadFailed as e:
            entry.status = "failed"
            entry.error = f"download: {e}"
            log.warning("download failed: %s — %s", entry.video_id, e)
            _save(manifest, entry)
            return

        entry.audio_path = str(audio_path)
        entry.status = "downloaded"
        entry.error = ""
        log.info(
            "downloaded: %s (%s, %ds)", entry.video_id, audio_path.name, entry.duration
        )
        if entry.duration and entry.duration > LONG_VIDEO_WARNING_SECONDS:
            log.warning(
                "long video (%ds > %ds): transcription may take a while: %s",
                entry.duration,
                LONG_VIDEO_WARNING_SECONDS,
                entry.video_id,
            )
        _save(manifest, entry)

    # 2. Transcribe.
    audio_path = _ensure_audio_path(entry, cfg.audio_dir)
    if audio_path is None:
        entry.status = "failed"
        entry.error = "audio file missing before transcription"
        log.warning("audio missing for %s, skipping", entry.video_id)
        _save(manifest, entry)
        return

    log.info("transcribe start: %s", entry.video_id)
    try:
        result = transcriber.transcribe(audio_path)
    except TranscriptionFailed as e:
        entry.status = "failed"
        entry.error = f"transcribe: {e}"
        # Keep audio for retry regardless of --keep-audio.
        log.warning("transcribe failed: %s — %s (audio kept for retry)", entry.video_id, e)
        _save(manifest, entry)
        return

    # 3. Write markdown.
    transcript_path = write_transcript(entry, result, cfg.transcripts_dir)
    entry.transcript_path = str(transcript_path)
    entry.status = "transcribed"
    entry.error = ""
    log.info("transcribed: %s -> %s", entry.video_id, transcript_path.name)

    # 4. Optionally drop the audio.
    if not cfg.keep_audio:
        try:
            audio_path.unlink()
            entry.audio_path = ""
        except OSError as e:
            log.warning("could not delete audio %s: %s", audio_path, e)

    _save(manifest, entry)


def run(cfg: Config) -> int:
    cfg.ensure_dirs()
    manifest = Manifest.load(cfg.manifest_path)

    discovered = enumerate_playlist(cfg.playlist_url)
    if not discovered:
        log.error("no videos found at %s", cfg.playlist_url)
        return 1
    added = manifest.merge_new(discovered)
    log.info("manifest: %d known, %d newly added", len(manifest.videos), added)
    manifest.save()

    todo = manifest.pending_or_failed()
    if cfg.limit is not None:
        todo = todo[: cfg.limit]
    log.info("processing %d videos this run", len(todo))

    if not todo:
        return 0

    transcriber = Transcriber(cfg.model, cfg.language)

    for entry in todo:
        if entry.status == "transcribed":
            continue
        try:
            process_video(entry, cfg, manifest, transcriber)
        except KeyboardInterrupt:
            log.warning("interrupted; manifest is up to date through last completed step")
            raise
        except Exception as e:
            # Catch-all so one bad video never aborts the run.
            entry.status = "failed"
            entry.error = f"unexpected: {type(e).__name__}: {e}"
            log.exception("unexpected error processing %s", entry.video_id)
            _save(manifest, entry)

    # Summary.
    counts: dict[str, int] = {}
    for v in manifest.videos.values():
        counts[v.status] = counts.get(v.status, 0) + 1
    log.info("done. status counts: %s", counts)
    return 0


def main(argv: list[str] | None = None) -> int:
    setup_logging()
    cfg = parse_args(argv)
    try:
        return run(cfg)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
