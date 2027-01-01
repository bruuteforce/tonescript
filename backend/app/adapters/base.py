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
    kind: str  # tts | music | asr
    available: bool
    active: bool
    license: str
    notes: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TranscriptionSegment:
    start: float
    end: float
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    language: str | None
    duration_sec: float
    engine_id: str
    segments: list[TranscriptionSegment]
    srt: str
    vtt: str

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "language": self.language,
            "duration_sec": round(self.duration_sec, 3),
            "engine": self.engine_id,
            "segments": [s.to_dict() for s in self.segments],
            "srt": self.srt,
            "vtt": self.vtt,
        }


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


class ASREngine(ABC):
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
    def list_languages(self) -> list[dict]:
        raise NotImplementedError

    @abstractmethod
    def transcribe(
        self,
        audio_path: Path,
        language: str | None = "en",
        keywords: list[str] | None = None,
    ) -> TranscriptionResult:
        raise NotImplementedError
