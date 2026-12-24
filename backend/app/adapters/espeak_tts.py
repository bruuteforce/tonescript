from pathlib import Path
import shutil
import subprocess
from .base import TTSEngine, VoiceInfo


ESPEAK_VOICES = [
    VoiceInfo("en-us-warm", "US Warm", "en-US", "female", "warm narration"),
    VoiceInfo("en-us-neutral", "US Neutral", "en-US", "female", "clear speech"),
    VoiceInfo("en-us-deep", "US Deep", "en-US", "male", "deep dramatic"),
    VoiceInfo("en-us-bright", "US Bright", "en-US", "female", "bright rhythmic"),
    VoiceInfo("en-gb-crisp", "UK Crisp", "en-GB", "male", "podcast host"),
    VoiceInfo("en-gb-calm", "UK Calm", "en-GB", "female", "calm storytelling"),
    VoiceInfo("hi-in-warm", "Hindi Local", "hi-IN", "female", "multilingual"),
]

# Maps unified ToneScript voice IDs to distinct eSpeak NG voices/pitches
ESPEAK_VOICE_CONFIG = {
    "en-us-warm": ("en-us+f3", 52, 152),
    "en-us-neutral": ("en-us+f2", 48, 160),
    "en-us-deep": ("en-us+m3", 32, 148),
    "en-us-bright": ("en-us+f4", 60, 168),
    "en-gb-crisp": ("en-gb+m2", 40, 162),
    "en-gb-calm": ("en-gb+f2", 50, 150),
    "hi-in-warm": ("hi+f2", 50, 150),
}

EMOTION_TUNING = {
    "neutral": (1.0, 0, 100),
    "whispering": (0.88, -6, 65),
    "calm": (0.91, -3, 85),
    "sad": (0.86, -8, 80),
    "low": (0.90, -12, 92),
    "tense": (1.03, 4, 110),
    "urgent": (1.14, 8, 125),
    "excited": (1.10, 10, 120),
    "singing": (0.95, 12, 112),
}


class EspeakTTSEngine(TTSEngine):
    """Zero-download local fallback TTS powered by eSpeak NG."""

    engine_id = "espeak"
    display_name = "eSpeak NG (Local Built-in)"
    license_name = "GPL-3.0 (external CLI)"

    def _binary(self) -> str | None:
        return shutil.which("espeak-ng") or shutil.which("espeak")

    def is_available(self) -> bool:
        return self._binary() is not None

    def availability_note(self) -> str:
        if self.is_available():
            return "Active local speech synthesizer (zero downloads). Install Kokoro-82M for studio neural voices."
        return "espeak-ng binary not found on PATH."

    def list_voices(self) -> list[VoiceInfo]:
        return list(ESPEAK_VOICES)

    def synthesize(
        self,
        text: str,
        output_wav: Path,
        voice: str = "en-us-warm",
        speed: float = 1.0,
        emotion: str = "neutral",
    ) -> Path:
        binary = self._binary()
        if not binary:
            raise RuntimeError("espeak-ng is not installed on this system.")

        output_wav.parent.mkdir(parents=True, exist_ok=True)
        espeak_voice, base_pitch, base_wpm = ESPEAK_VOICE_CONFIG.get(voice, ("en-us+f3", 50, 155))
        spd_mult, pitch_delta, amp = EMOTION_TUNING.get(emotion, (1.0, 0, 100))

        final_wpm = max(80, min(320, int(round(base_wpm * float(speed) * spd_mult))))
        final_pitch = max(10, min(95, base_pitch + pitch_delta))

        cmd = [
            binary,
            "-v", espeak_voice,
            "-p", str(final_pitch),
            "-s", str(final_wpm),
            "-a", str(amp),
            "-w", str(output_wav),
            "--",
            text,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(f"eSpeak NG failed: {result.stderr.strip()}")
        return output_wav
