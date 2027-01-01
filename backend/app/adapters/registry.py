from .base import TTSEngine, MusicEngine, ASREngine, EngineStatus, VoiceInfo
from .kokoro_tts import KokoroTTSEngine
from .kokoro_manager import get_kokoro_manager
from .espeak_tts import EspeakTTSEngine
from .acestep_music import AceStepMusicEngine
from .tinyasr_stt import TinyASREngine
from ..core.config import get_settings


class EngineRegistry:
    """Discovers and selects the best available TTS, music, and ASR engines."""

    def __init__(self) -> None:
        kokoro = KokoroTTSEngine()
        get_kokoro_manager().set_on_change(kokoro.reset)
        self.tts_engines: dict[str, TTSEngine] = {
            "kokoro": kokoro,
            "espeak": EspeakTTSEngine(),
        }
        self.music_engines: dict[str, MusicEngine] = {
            "acestep": AceStepMusicEngine(),
        }
        self.asr_engines: dict[str, ASREngine] = {
            "tinyasr": TinyASREngine(),
        }

    def get_active_tts(self) -> TTSEngine:
        preferred = get_settings().tts_backend.lower()
        if preferred in self.tts_engines and self.tts_engines[preferred].is_available():
            return self.tts_engines[preferred]
        for candidate in ("kokoro", "espeak"):
            engine = self.tts_engines[candidate]
            if engine.is_available():
                return engine
        raise RuntimeError(
            "No TTS engine is available. Install espeak-ng or configure Kokoro-82M in models/kokoro/."
        )

    def get_active_music(self) -> MusicEngine | None:
        for engine in self.music_engines.values():
            if engine.is_available():
                return engine
        return None

    def get_active_asr(self) -> ASREngine:
        preferred = get_settings().asr_backend.lower()
        if preferred in self.asr_engines and self.asr_engines[preferred].is_available():
            return self.asr_engines[preferred]
        for engine in self.asr_engines.values():
            if engine.is_available():
                return engine
        raise RuntimeError(
            "No speech-to-text engine is available. Install backend/requirements-tinyasr.txt to enable Dictate & Audio import."
        )

    def list_voices(self) -> list[VoiceInfo]:
        try:
            return self.get_active_tts().list_voices()
        except RuntimeError:
            return self.tts_engines["kokoro"].list_voices()

    def status_report(self) -> list[EngineStatus]:
        active_tts_id = None
        try:
            active_tts_id = self.get_active_tts().engine_id
        except RuntimeError:
            pass

        active_asr_id = None
        try:
            active_asr_id = self.get_active_asr().engine_id
        except RuntimeError:
            pass

        report: list[EngineStatus] = []
        for eng in self.tts_engines.values():
            report.append(
                EngineStatus(
                    id=eng.engine_id,
                    name=eng.display_name,
                    kind="tts",
                    available=eng.is_available(),
                    active=(eng.engine_id == active_tts_id),
                    license=eng.license_name,
                    notes=eng.availability_note(),
                )
            )
        for eng in self.asr_engines.values():
            report.append(
                EngineStatus(
                    id=eng.engine_id,
                    name=eng.display_name,
                    kind="asr",
                    available=eng.is_available(),
                    active=(eng.engine_id == active_asr_id),
                    license=eng.license_name,
                    notes=eng.availability_note(),
                )
            )
        for eng in self.music_engines.values():
            avail = eng.is_available()
            report.append(
                EngineStatus(
                    id=eng.engine_id,
                    name=eng.display_name,
                    kind="music",
                    available=avail,
                    active=avail,
                    license=eng.license_name,
                    notes=eng.availability_note(),
                )
            )
        return report


_registry: EngineRegistry | None = None


def get_registry() -> EngineRegistry:
    global _registry
    if _registry is None:
        _registry = EngineRegistry()
    return _registry
