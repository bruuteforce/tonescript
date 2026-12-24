from pathlib import Path
import httpx
from .base import MusicEngine
from ..core.config import get_settings


class AceStepMusicEngine(MusicEngine):
    """
    Adapter for an optional self-hosted or cloud ACE-Step 1.5 server (MIT license).

    When `TONESCRIPT_ACESTEP_API_URL` is configured, Song mode sends structured
    lyrics + genre/BPM/key metadata to that endpoint. Otherwise ToneScript falls
    back gracefully to a beat-backed rhythmic vocal preview generated locally.
    """

    engine_id = "acestep"
    display_name = "ACE-Step 1.5 (Remote / GPU)"
    license_name = "MIT"

    def __init__(self) -> None:
        settings = get_settings()
        self.api_url = settings.acestep_api_url.rstrip("/")
        self.api_key = settings.acestep_api_key

    def is_available(self) -> bool:
        return bool(self.api_url)

    def availability_note(self) -> str:
        if self.is_available():
            return f"Connected to ACE-Step endpoint at {self.api_url}."
        return "Optional: set TONESCRIPT_ACESTEP_API_URL to enable full AI singing & music generation."

    def generate_song(
        self,
        lyrics: str,
        output_wav: Path,
        genre: str = "indie synth-pop",
        bpm: int = 110,
        musical_key: str = "A minor",
        duration_sec: float = 30.0,
    ) -> Path:
        if not self.is_available():
            raise RuntimeError("ACE-Step API URL is not configured.")

        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "prompt": f"{genre}, {bpm} bpm, key of {musical_key}",
            "lyrics": lyrics,
            "duration": max(10.0, min(600.0, duration_sec)),
        }
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=300.0) as client:
            resp = client.post(f"{self.api_url}/generate", json=payload, headers=headers)
            resp.raise_for_status()
            output_wav.write_bytes(resp.content)
        return output_wav
