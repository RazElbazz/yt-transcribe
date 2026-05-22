import ctypes
import importlib
import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


class TranscriptionFailed(Exception):
    pass


# pip-installed nvidia wheels that ship the CUDA runtime libraries ctranslate2
# dlopen()s on demand. Preloading them with RTLD_GLOBAL makes their symbols visible
# without having to set LD_LIBRARY_PATH before Python starts. These are namespace
# packages, so we use __path__ rather than __file__.
_CUDA_WHEEL_MODULES = ["nvidia.cublas.lib", "nvidia.cudnn.lib"]


def _preload_cuda_libraries() -> None:
    loaded = 0
    for module_name in _CUDA_WHEEL_MODULES:
        try:
            mod = importlib.import_module(module_name)
        except ImportError:
            continue
        for lib_dir in list(getattr(mod, "__path__", []) or []):
            if not os.path.isdir(lib_dir):
                continue
            for fname in sorted(os.listdir(lib_dir)):
                if not fname.startswith("lib") or ".so" not in fname:
                    continue
                try:
                    ctypes.CDLL(os.path.join(lib_dir, fname), mode=ctypes.RTLD_GLOBAL)
                    loaded += 1
                except OSError as e:
                    log.debug("failed to preload %s: %s", fname, e)
    if loaded:
        log.info("preloaded %d CUDA libs from nvidia wheels", loaded)


class Transcriber:
    """Lazy wrapper around faster-whisper. Mirrors transcribe_all.py's call style."""

    def __init__(self, model_size: str, language: str | None) -> None:
        self.model_size = model_size
        self.language = language or None
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        _preload_cuda_libraries()
        from faster_whisper import WhisperModel

        log.info("loading whisper model %s (cuda, float16)", self.model_size)
        self._model = WhisperModel(
            self.model_size, device="cuda", compute_type="float16"
        )
        return self._model

    def transcribe(self, audio_path: Path) -> dict[str, Any]:
        """Transcribe one audio file. Returns {"text": str, "segments": [...], "language": str}.

        Each segment is {"start": float, "end": float, "text": str}.
        Raises TranscriptionFailed on any error.
        """
        model = self._load()
        try:
            segments_iter, info = model.transcribe(
                str(audio_path),
                language=self.language,
                vad_filter=True,
                beam_size=5,
            )
            segments: list[dict[str, Any]] = []
            text_parts: list[str] = []
            for seg in segments_iter:
                t = seg.text.strip()
                if not t:
                    continue
                segments.append(
                    {"start": float(seg.start), "end": float(seg.end), "text": t}
                )
                text_parts.append(t)
        except Exception as e:
            raise TranscriptionFailed(f"{type(e).__name__}: {e}") from e

        return {
            "text": " ".join(text_parts),
            "segments": segments,
            "language": getattr(info, "language", self.language or ""),
        }
