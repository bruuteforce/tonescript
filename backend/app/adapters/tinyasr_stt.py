import importlib.util
from pathlib import Path
import shutil
import threading
from .base import ASREngine, TranscriptionResult, TranscriptionSegment
from ..core.config import get_settings


TINYASR_LANGUAGES = [
    {"code": "en", "name": "English"},
    {"code": "hi", "name": "Hindi"},
    {"code": "mr", "name": "Marathi"},
    {"code": "ur", "name": "Urdu"},
    {"code": "ta", "name": "Tamil"},
    {"code": "te", "name": "Telugu"},
    {"code": "kn", "name": "Kannada"},
    {"code": "ml", "name": "Malayalam"},
    {"code": "gu", "name": "Gujarati"},
    {"code": "bn", "name": "Bengali"},
    {"code": "pa", "name": "Punjabi"},
    {"code": "es", "name": "Spanish"},
    {"code": "fr", "name": "French"},
    {"code": "de", "name": "German"},
    {"code": "it", "name": "Italian"},
    {"code": "pt", "name": "Portuguese"},
    {"code": "ar", "name": "Arabic"},
    {"code": "fa", "name": "Persian"},
    {"code": "ru", "name": "Russian"},
    {"code": "ja", "name": "Japanese"},
    {"code": "ko", "name": "Korean"},
    {"code": "zh", "name": "Chinese"},
    {"code": "auto", "name": "Auto-detect (slower on short clips)"},
]


def is_tinyasr_installed() -> bool:
    return importlib.util.find_spec("tinyasr_kit") is not None


class TinyASREngine(ASREngine):
    """
    Offline CPU speech-to-text powered by Telegram's TinyASR (`tinyasr-kit`).

    Language packs (~31-38 MB each) download automatically on first use into
    `models/tinyasr/` and stay cached across Docker container upgrades.
    Uses `beam_size=1` by default to avoid upstream fast-speech sentence drops.
    """

    engine_id = "tinyasr"
    display_name = "TinyASR (Local CPU)"
    license_name = "Apache-2.0"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._instance = None

    @property
    def model_dir(self) -> Path:
        path = get_settings().models_dir / "tinyasr"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def reset(self) -> None:
        with self._lock:
            self._instance = None

    def is_available(self) -> bool:
        return is_tinyasr_installed()

    def cache_info(self) -> dict:
        files: list[str] = []
        total_bytes = 0
        if self.model_dir.is_dir():
            for p in sorted(self.model_dir.rglob("*")):
                if p.is_file():
                    files.append(p.name)
                    total_bytes += p.stat().st_size
        return {
            "model_dir": str(self.model_dir),
            "cached_files": files,
            "disk_mb": round(total_bytes / (1024 * 1024), 1),
        }

    def availability_note(self) -> str:
        if not self.is_available():
            return "Optional: install backend/requirements-tinyasr.txt to enable offline Dictate & Audio import."
        info = self.cache_info()
        if info["cached_files"]:
            return f"Ready ({len(info['cached_files'])} cached files · {info['disk_mb']} MB). Downloads ~32 MB per new language on first use."
        return "Runtime ready. Downloads a ~32–38 MB pack into models/tinyasr/ on first dictation or audio import."

    def list_languages(self) -> list[dict]:
        return list(TINYASR_LANGUAGES)

    def _load(self):
        with self._lock:
            if self._instance is None:
                from tinyasr_kit import Transcriber  # type: ignore

                # Keep max_loaded_models=2 so memory stays small on Raspberry Pi 5 (4GB)
                self._instance = Transcriber(
                    model_dir=str(self.model_dir),
                    max_loaded_models=2,
                    paragraphs=True,
                )
            return self._instance

    def clear_cache(self) -> dict:
        with self._lock:
            self._instance = None
            if self.model_dir.is_dir():
                for item in self.model_dir.iterdir():
                    if item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        item.unlink(missing_ok=True)
        return self.cache_info()

    def transcribe(
        self,
        audio_path: Path,
        language: str | None = "en",
        keywords: list[str] | None = None,
    ) -> TranscriptionResult:
        if not self.is_available():
            raise RuntimeError("tinyasr-kit is not installed. Install backend/requirements-tinyasr.txt first.")

        transcriber = self._load()
        lang_arg = None if (not language or language.strip().lower() == "auto") else language.strip().lower()
        clean_keywords = [k.strip() for k in (keywords or []) if k.strip()]

        kwargs = {"beam_size": 1}
        if clean_keywords:
            kwargs["keywords"] = clean_keywords

        with self._lock:
            transcript = transcriber.transcribe(str(audio_path), language=lang_arg, **kwargs)

        segments = [
            TranscriptionSegment(
                start=round(float(seg.start), 3),
                end=round(float(seg.end), 3),
                text=str(seg.text).strip(),
            )
            for seg in (transcript.segments or [])
            if str(seg.text).strip()
        ]

        return TranscriptionResult(
            text=(transcript.text or "").strip(),
            language=transcript.language or lang_arg,
            duration_sec=float(transcript.duration or 0.0),
            engine_id=self.engine_id,
            segments=segments,
            srt=transcript.to_srt() if segments else "",
            vtt=transcript.to_vtt() if segments else "",
        )
