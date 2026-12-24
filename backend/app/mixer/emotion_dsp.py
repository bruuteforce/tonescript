"""
Single source of truth for per-emotion pacing adjustments and FFmpeg DSP chains.

Lightweight neural TTS models like Kokoro-82M have no native acting/emotion prompt.
These profiles apply subtle, predictable pacing (speed + pause gap) and studio
DSP shaping (EQ, pitch nudge, compression, gain) so every emotion cue is audibly
distinct while keeping manual `spd` and `gap` values visible and intact.
"""

from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class EmotionProfile:
    id: str
    label: str
    speed_mult: float
    pause_mult: float
    pitch_ratio: float
    gain: float
    ffmpeg_af: str
    summary: str

    def to_dict(self) -> dict:
        return asdict(self)


EMOTION_PROFILES: dict[str, EmotionProfile] = {
    "neutral": EmotionProfile(
        id="neutral",
        label="neutral",
        speed_mult=1.00,
        pause_mult=1.00,
        pitch_ratio=1.00,
        gain=1.00,
        ffmpeg_af="",
        summary="Natural unmodified voice",
    ),
    "calm": EmotionProfile(
        id="calm",
        label="calm",
        speed_mult=0.92,
        pause_mult=1.25,
        pitch_ratio=0.99,
        gain=0.94,
        ffmpeg_af="equalizer=f=220:t=q:w=1.2:g=2.2,lowpass=f=7600,acompressor=threshold=-21dB:ratio=2.0:attack=24:release=220",
        summary="warm EQ · softened highs · relaxed pace",
    ),
    "whispering": EmotionProfile(
        id="whispering",
        label="whispering",
        speed_mult=0.89,
        pause_mult=1.20,
        pitch_ratio=1.01,
        gain=0.58,
        ffmpeg_af="highpass=f=260,equalizer=f=5200:t=q:w=1.2:g=4.5,acompressor=threshold=-24dB:ratio=3.2:attack=8:release=110",
        summary="bass cut · airy 5 kHz lift · quiet close-mic",
    ),
    "sad": EmotionProfile(
        id="sad",
        label="sad",
        speed_mult=0.86,
        pause_mult=1.35,
        pitch_ratio=0.97,
        gain=0.84,
        ffmpeg_af="lowpass=f=5800,equalizer=f=200:t=q:w=1.1:g=1.6,acompressor=threshold=-22dB:ratio=1.8:attack=25:release=260",
        summary="darker EQ · −3% pitch · softer · longer gaps",
    ),
    "low": EmotionProfile(
        id="low",
        label="low",
        speed_mult=0.90,
        pause_mult=1.15,
        pitch_ratio=0.94,
        gain=0.86,
        ffmpeg_af="equalizer=f=135:t=q:w=1.0:g=3.4,lowpass=f=6400,acompressor=threshold=-20dB:ratio=2.5:attack=16:release=190",
        summary="deep chest boost · −6% pitch · restrained",
    ),
    "tense": EmotionProfile(
        id="tense",
        label="tense",
        speed_mult=1.04,
        pause_mult=0.80,
        pitch_ratio=1.01,
        gain=1.06,
        ffmpeg_af="highpass=f=125,equalizer=f=2800:t=q:w=1.3:g=2.8,acompressor=threshold=-19dB:ratio=3.8:attack=6:release=95",
        summary="tight low-cut · edgy 2.8 kHz presence · compressed",
    ),
    "urgent": EmotionProfile(
        id="urgent",
        label="urgent",
        speed_mult=1.14,
        pause_mult=0.65,
        pitch_ratio=1.02,
        gain=1.15,
        ffmpeg_af="highpass=f=140,equalizer=f=3800:t=q:w=1.2:g=3.6,acompressor=threshold=-17dB:ratio=4.2:attack=5:release=85",
        summary="sharp presence · punchy compression · tighter gaps",
    ),
    "excited": EmotionProfile(
        id="excited",
        label="excited",
        speed_mult=1.10,
        pause_mult=0.78,
        pitch_ratio=1.035,
        gain=1.12,
        ffmpeg_af="equalizer=f=5600:t=q:w=1.1:g=2.8,equalizer=f=240:t=q:w=1.0:g=1.2,acompressor=threshold=-18dB:ratio=3.0:attack=8:release=110",
        summary="bright highs · +3.5% pitch · higher energy",
    ),
    "singing": EmotionProfile(
        id="singing",
        label="singing",
        speed_mult=0.96,
        pause_mult=1.00,
        pitch_ratio=1.02,
        gain=1.05,
        ffmpeg_af="equalizer=f=300:t=q:w=1.1:g=1.5,equalizer=f=4800:t=q:w=1.2:g=2.2,aecho=0.8:0.88:55:0.16,acompressor=threshold=-18dB:ratio=2.6:attack=10:release=160",
        summary="light shimmer · subtle room tail · rhythmic",
    ),
}

# Bump when DSP filters change so segment WAV cache invalidates automatically
DSP_VERSION = "v2"


def get_emotion_profile(emotion: str) -> EmotionProfile:
    key = (emotion or "neutral").strip().lower()
    return EMOTION_PROFILES.get(key, EMOTION_PROFILES["neutral"])


def effective_speed(base_speed: float, emotion: str) -> float:
    prof = get_emotion_profile(emotion)
    return round(max(0.6, min(1.6, float(base_speed) * prof.speed_mult)), 2)


def effective_pause_ms(base_pause_ms: int, emotion: str) -> int:
    prof = get_emotion_profile(emotion)
    if base_pause_ms <= 0:
        return 0
    return int(max(50, min(5000, round(int(base_pause_ms) * prof.pause_mult))))


def list_emotion_profiles() -> list[dict]:
    return [p.to_dict() for p in EMOTION_PROFILES.values()]


def build_emotion_filter_chain(emotion: str, sample_rate: int = 24000) -> str:
    """
    Build an FFmpeg `-af` filter graph for the requested emotion.
    Returns empty string when no DSP shaping is needed.
    """
    prof = get_emotion_profile(emotion)
    parts: list[str] = []

    if abs(prof.pitch_ratio - 1.0) >= 0.005:
        shifted_rate = int(round(sample_rate * prof.pitch_ratio))
        comp_tempo = max(0.5, min(2.0, 1.0 / prof.pitch_ratio))
        # Shift pitch via sample rate, resample back, then compensate tempo
        parts.append(f"aresample={sample_rate},asetrate={shifted_rate},aresample={sample_rate},atempo={comp_tempo:.4f}")

    if prof.ffmpeg_af:
        parts.append(prof.ffmpeg_af)

    if abs(prof.gain - 1.0) >= 0.01:
        parts.append(f"volume={prof.gain:.3f}")

    return ",".join(parts)
