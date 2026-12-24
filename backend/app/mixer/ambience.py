"""
Zero-dependency procedural ambience beds and subtle SFX cues using Python stdlib.

Produces warm, copyright-free audio beds so Narration, Movie/Drama, Podcast,
and Song contexts genuinely sound distinct out of the box—even before attaching
external sample packs or GPU AI music models like ACE-Step 1.5.
"""

from pathlib import Path
import math
import random
import struct
import wave


SAMPLE_RATE = 24000


def _write_mono_wav(path: Path, samples: list[float], sample_rate: int = SAMPLE_RATE) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for s in samples:
            clamped = max(-0.98, min(0.98, s))
            frames += struct.pack("<h", int(clamped * 32767))
        wf.writeframes(bytes(frames))
    return path


def _note_freq(midi: int) -> float:
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def generate_sfx_cue(cue_name: str, output_wav: Path, duration_sec: float = 2.2) -> Path:
    """Synthesize a clean, recognizable SFX cue for timeline playback."""
    sr = SAMPLE_RATE
    total = max(int(sr * 0.6), int(sr * duration_sec))
    rng = random.Random(42)
    cue = cue_name.strip().lower()
    out: list[float] = [0.0] * total

    if cue == "thunder":
        lp = 0.0
        for i in range(total):
            t = i / sr
            env = math.exp(-t * 1.15) * min(1.0, t / 0.08)
            white = rng.uniform(-1.0, 1.0)
            lp = lp + 0.035 * (white - lp)
            sub = math.sin(2 * math.pi * (46.0 - 12.0 * min(1.0, t / duration_sec)) * t)
            out[i] = (lp * 2.8 + sub * 0.35) * env * 0.65

    elif cue in ("rain", "wind"):
        lp = 0.0
        alpha = 0.14 if cue == "rain" else 0.045
        for i in range(total):
            t = i / sr
            fade = min(1.0, t / 0.35) * min(1.0, (duration_sec - t) / 0.45)
            white = rng.uniform(-1.0, 1.0)
            lp = lp + alpha * (white - lp)
            mod = 0.72 + 0.28 * math.sin(2 * math.pi * (0.4 if cue == "wind" else 1.7) * t)
            out[i] = lp * fade * mod * (0.65 if cue == "rain" else 0.9)

    elif cue == "door_knock":
        for k_time in (0.12, 0.42, 0.74):
            start = int(k_time * sr)
            for j in range(int(0.18 * sr)):
                idx = start + j
                if idx >= total:
                    break
                dt = j / sr
                env = math.exp(-dt * 28.0)
                thud = math.sin(2 * math.pi * 115.0 * dt) + 0.5 * math.sin(2 * math.pi * 240.0 * dt)
                click = rng.uniform(-0.3, 0.3) * math.exp(-dt * 90.0)
                out[idx] += (thud * 0.45 + click) * env

    elif cue == "footsteps":
        step_gap = 0.48
        k = 0.08
        while k < duration_sec - 0.15:
            start = int(k * sr)
            for j in range(int(0.16 * sr)):
                idx = start + j
                if idx >= total:
                    break
                dt = j / sr
                env = math.exp(-dt * 24.0)
                noise = rng.uniform(-0.7, 0.7) * math.exp(-dt * 35.0)
                heel = math.sin(2 * math.pi * 88.0 * dt) * 0.45
                out[idx] += (noise * 0.4 + heel) * env * 0.7
            k += step_gap

    elif cue == "riser":
        phase = 0.0
        for i in range(total):
            u = i / total
            freq = 90.0 + (480.0 * (u ** 2.1))
            phase += 2 * math.pi * freq / sr
            env = (u ** 1.4) * min(1.0, (1.0 - u) * 10.0)
            out[i] = (math.sin(phase) * 0.35 + rng.uniform(-0.18, 0.18)) * env * 0.75

    else:  # chime / gentle transition bell
        freqs = (523.25, 659.25, 783.99, 1046.5)
        for i in range(total):
            t = i / sr
            val = 0.0
            for idx, f in enumerate(freqs):
                dt = t - idx * 0.08
                if dt > 0:
                    val += math.sin(2 * math.pi * f * dt) * math.exp(-dt * 2.8) * (0.28 / (idx * 0.35 + 1.0))
            out[i] = val * 0.85

    return _write_mono_wav(output_wav, out, sr)


def generate_ambience_bed(
    bed_id: str,
    output_wav: Path,
    duration_sec: float,
    bpm: int = 104,
) -> Path | None:
    """Synthesize a seamless background ambience/music bed matching the target duration."""
    if not bed_id or bed_id == "none":
        return None

    sr = SAMPLE_RATE
    total = max(sr, int(sr * max(2.0, duration_sec)))
    rng = random.Random(101)
    out: list[float] = [0.0] * total
    fade_samples = min(int(sr * 1.2), total // 6)

    if bed_id == "warm_pad":
        chords = [
            (_note_freq(48), _note_freq(55), _note_freq(64)),
            (_note_freq(45), _note_freq(52), _note_freq(60)),
            (_note_freq(41), _note_freq(48), _note_freq(57)),
            (_note_freq(43), _note_freq(50), _note_freq(59)),
        ]
        chord_len = 6.0
        for i in range(total):
            t = i / sr
            c_idx = int(t // chord_len) % len(chords)
            freqs = chords[c_idx]
            swell = 0.65 + 0.35 * math.sin(2 * math.pi * (t / chord_len) - math.pi / 2)
            s = sum(math.sin(2 * math.pi * f * t) for f in freqs) / 3.0
            s += 0.25 * math.sin(2 * math.pi * freqs[0] * 0.5 * t)
            out[i] = s * swell * 0.32

    elif bed_id == "cinematic_tension":
        lp = 0.0
        for i in range(total):
            t = i / sr
            drone = (
                0.45 * math.sin(2 * math.pi * 55.0 * t)
                + 0.28 * math.sin(2 * math.pi * 82.41 * t)
                + 0.20 * math.sin(2 * math.pi * (110.0 + 1.2 * math.sin(2 * math.pi * 0.11 * t)) * t)
            )
            pulse = 0.62 + 0.38 * math.sin(2 * math.pi * 0.28 * t)
            lp = lp + 0.015 * (rng.uniform(-1.0, 1.0) - lp)
            out[i] = (drone * pulse * 0.32) + (lp * 0.42)

    elif bed_id == "rain_ambience":
        lp = 0.0
        lp2 = 0.0
        for i in range(total):
            t = i / sr
            w = rng.uniform(-1.0, 1.0)
            lp = lp + 0.12 * (w - lp)
            lp2 = lp2 + 0.025 * (lp - lp2)
            gust = 0.78 + 0.22 * math.sin(2 * math.pi * 0.09 * t)
            out[i] = (lp * 0.22 + lp2 * 0.45) * gust

    elif bed_id in ("podcast_bed", "synth_beat"):
        beat_sec = 60.0 / max(72, min(148, bpm or 104))
        is_song = bed_id == "synth_beat"
        bass_notes = [_note_freq(45), _note_freq(41), _note_freq(48), _note_freq(43)]
        arp_notes = [_note_freq(57), _note_freq(60), _note_freq(64), _note_freq(67)]

        for i in range(total):
            t = i / sr
            beat_idx = int(t / beat_sec)
            bt = t % beat_sec
            val = 0.0

            # Kick on beats 0 and 2 (or every beat gently on song)
            if is_song or (beat_idx % 2 == 0):
                kick_env = math.exp(-bt * (18.0 if is_song else 26.0))
                kick_freq = 48.0 + 90.0 * math.exp(-bt * 35.0)
                val += math.sin(2 * math.pi * kick_freq * bt) * kick_env * (0.48 if is_song else 0.22)

            # Soft hat on off-beats
            half_bt = (t + beat_sec * 0.5) % beat_sec
            hat_env = math.exp(-half_bt * 45.0)
            val += rng.uniform(-1.0, 1.0) * hat_env * (0.14 if is_song else 0.06)

            # Warm bass root
            bar_idx = (beat_idx // 4) % len(bass_notes)
            bf = bass_notes[bar_idx]
            val += math.sin(2 * math.pi * bf * t) * (0.20 if is_song else 0.14)

            # Gentle chord/arp sparkle
            af = arp_notes[beat_idx % len(arp_notes)]
            arp_env = math.exp(-bt * (4.5 if is_song else 6.0))
            val += math.sin(2 * math.pi * af * t) * arp_env * (0.18 if is_song else 0.10)

            out[i] = val * 0.68

    else:
        return None

    # Apply smooth fade-in and fade-out
    for i in range(fade_samples):
        g = i / max(1, fade_samples)
        out[i] *= g
        out[total - 1 - i] *= g

    return _write_mono_wav(output_wav, out, sr)
