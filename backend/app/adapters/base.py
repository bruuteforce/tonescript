from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
from pathlib import Path


@dataclass(frozen=True)
class VoiceInfo:
    id: str
    name: str
    language: str
    gender: str
    style: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class EngineStatus:
    id: str
    name: str
    kind: str  # tts | music
    available: bool
    active: bool
    license: str
    notes: str

    def to_dict(self) -> dict:
        return asdict(self)


class TTSEngine(ABC):
    engine_id: str
    display_name: str
    license_name: str

    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def availability_note(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def list_voices(self) -> list[VoiceInfo]:
        raise NotImplementedError

    @abstractmethod
    def synthesize(
        self,
        text: str,
        output_wav: Path,
        voice: str = "en-us-warm",
        speed: float = 1.0,
        emotion: str = "neutral",
    ) -> Path:
        raise NotImplementedError


class MusicEngine(ABC):
    engine_id: str
    display_name: str
    license_name: str

    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def availability_note(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def generate_song(
        self,
        lyrics: str,
        output_wav: Path,
        genre: str = "indie synth-pop",
        bpm: int = 110,
        musical_key: str = "A minor",
        duration_sec: float = 30.0,
    ) -> Path:
        raise NotImplementedError
