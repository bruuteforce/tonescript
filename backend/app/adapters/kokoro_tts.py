from pathlib import Path
from .base import TTSEngine, VoiceInfo
from .kokoro_manager import VOICES_FILE, detect_installed_variant, is_kokoro_package_installed
from ..core.config import get_settings


KOKORO_VOICES = [
    VoiceInfo("en-us-warm", "Heart (US Warm)", "en-US", "female", "warm narration"),
    VoiceInfo("en-us-neutral", "Bella (US Clear)", "en-US", "female", "clear expressive"),
    VoiceInfo("en-us-deep", "Adam (US Deep)", "en-US", "male", "dramatic narration"),
    VoiceInfo("en-us-bright", "Nicole (US Bright)", "en-US", "female", "upbeat & lyric"),
    VoiceInfo("en-gb-crisp", "George (UK Crisp)", "en-GB", "male", "documentary & podcast"),
    VoiceInfo("en-gb-calm", "Emma (UK Calm)", "en-GB", "female", "audiobook"),
    VoiceInfo("hi-in-warm", "Alpha (Hindi)", "hi-IN", "female", "multilingual narration"),
]

KOKORO_VOICE_MAP = {
    "en-us-warm": "af_heart",
    "en-us-neutral": "af_bella",
    "en-us-deep": "am_adam",
    "en-us-bright": "af_nicole",
    "en-gb-crisp": "bm_george",
    "en-gb-calm": "bf_emma",
    "hi-in-warm": "hf_alpha",
}


class KokoroTTSEngine(TTSEngine):
    """
    Optional Apache 2.0 Kokoro-82M ONNX neural TTS engine.

    Supports INT8 (compact for Pi 5 4GB), FP16 (balanced), and FP32 (full)
    model variants placed or downloaded via ToneScript into `models/kokoro/`.
    """

    engine_id = "kokoro"
    display_name = "Kokoro-82M (ONNX)"
    license_name = "Apache-2.0"

    def __init__(self) -> None:
        settings = get_settings()
        self.model_dir = settings.models_dir / "kokoro"
        self.voices_path = self.model_dir / VOICES_FILE["filename"]
        self._instance = None
        self._loaded_model_file: str | None = None

    def reset(self) -> None:
        """Clear cached ONNX session after downloading, switching, or removing weights."""
        self._instance = None
        self._loaded_model_file = None

    def _active_variant(self):
        return detect_installed_variant(self.model_dir)

    def is_available(self) -> bool:
        return is_kokoro_package_installed() and self._active_variant() is not None

    def availability_note(self) -> str:
        variant = self._active_variant()
        if not is_kokoro_package_installed():
            if variant is not None:
                return f"Weights ready ({variant.label}), but install backend/requirements-kokoro.txt to activate."
            return "Optional: install backend/requirements-kokoro.txt, then download a voice pack below."
        if variant is None:
            return "Runtime ready. Click Download below to fetch Kokoro-82M neural voices."
        return f"Ready ({variant.label}: {variant.filename}) for local neural TTS on CPU."

    def list_voices(self) -> list[VoiceInfo]:
        return list(KOKORO_VOICES)

    def _load(self):
        variant = self._active_variant()
        if variant is None:
            raise RuntimeError("Kokoro model weights are not installed. Download them from Engine Diagnostics.")
        model_path = self.model_dir / variant.filename
        if self._instance is None or self._loaded_model_file != variant.filename:
            from kokoro_onnx import Kokoro  # type: ignore

            self._instance = Kokoro(str(model_path), str(self.voices_path))
            self._loaded_model_file = variant.filename
        return self._instance

    def synthesize(
        self,
        text: str,
        output_wav: Path,
        voice: str = "en-us-warm",
        speed: float = 1.0,
        emotion: str = "neutral",
    ) -> Path:
        import soundfile as sf  # type: ignore

        kokoro = self._load()
        mapped_voice = KOKORO_VOICE_MAP.get(voice, voice if "_" in voice else "af_heart")
        lang = "hi" if mapped_voice.startswith("h") else ("en-gb" if mapped_voice.startswith("b") else "en-us")

        emotion_speed_mult = {
            "whispering": 0.9,
            "calm": 0.93,
            "sad": 0.88,
            "low": 0.92,
            "tense": 1.02,
            "urgent": 1.12,
            "excited": 1.09,
        }.get(emotion, 1.0)

        final_speed = max(0.6, min(1.6, float(speed) * emotion_speed_mult))
        samples, sample_rate = kokoro.create(text, voice=mapped_voice, speed=final_speed, lang=lang)
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(output_wav), samples, sample_rate)
        return output_wav
