import hashlib
import shutil
import subprocess
from pathlib import Path
from ..adapters.base import TTSEngine
from .ambience import generate_ambience_bed, generate_sfx_cue
from .emotion_dsp import DSP_VERSION, build_emotion_filter_chain


MASTER_FILTERS = {
    "audiobook": "highpass=f=75,equalizer=f=220:t=q:w=1.2:g=1.8,equalizer=f=3200:t=q:w=1.4:g=1.6,acompressor=threshold=-20dB:ratio=2.4:attack=18:release=180",
    "cinema": "highpass=f=65,equalizer=f=120:t=q:w=1.0:g=2.4,aecho=0.8:0.86:48:0.18,acompressor=threshold=-19dB:ratio=3.0:attack=12:release=220",
    "podcast": "highpass=f=90,equalizer=f=180:t=q:w=1.1:g=1.5,equalizer=f=4200:t=q:w=1.3:g=2.8,acompressor=threshold=-18dB:ratio=3.5:attack=8:release=120",
    "song": "highpass=f=60,equalizer=f=100:t=q:w=0.9:g=2.6,equalizer=f=5000:t=q:w=1.2:g=2.0,acompressor=threshold=-16dB:ratio=2.8:attack=10:release=140",
    "clean": "highpass=f=65,acompressor=threshold=-20dB:ratio=2.0:attack=15:release=150",
}


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def probe_duration(media_path: Path) -> float:
    if not media_path.is_file() or not has_ffmpeg():
        return 0.0
    res = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    try:
        return round(float(res.stdout.strip()), 3)
    except ValueError:
        return 0.0


def segment_cache_key(
    engine_id: str,
    seg_type: str,
    text: str,
    voice: str,
    speed: float,
    emotion: str,
    meta: dict,
    use_emotion_dsp: bool = True,
) -> str:
    dsp_tag = DSP_VERSION if (use_emotion_dsp and seg_type != "sfx") else "nodsp"
    payload = f"{engine_id}|{dsp_tag}|{seg_type}|{text}|{voice}|{speed:.2f}|{emotion}|{sorted(meta.items())}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _normalize_wav_segment(src: Path, dst: Path, extra_af: str = "") -> Path:
    cmd = ["ffmpeg", "-y", "-i", str(src)]
    if extra_af:
        cmd.extend(["-af", extra_af])
    cmd.extend(["-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(dst)])
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg segment normalize failed: {res.stderr[-300:]}")
    return dst


def _create_silence_wav(dst: Path, duration_ms: int) -> Path:
    sec = max(0.05, duration_ms / 1000.0)
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono",
        "-t", f"{sec:.3f}",
        "-c:a", "pcm_s16le",
        str(dst),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg silence generation failed: {res.stderr[-300:]}")
    return dst


def render_single_segment(
    tts: TTSEngine,
    seg_type: str,
    text: str,
    voice: str,
    speed: float,
    emotion: str,
    meta: dict,
    cache_dir: Path,
    use_emotion_dsp: bool = True,
) -> tuple[Path, float, str]:
    """Render one segment to a cached normalized 24kHz mono WAV with optional emotion DSP."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = segment_cache_key(
        tts.engine_id,
        seg_type,
        text,
        voice,
        speed,
        emotion,
        meta,
        use_emotion_dsp=use_emotion_dsp,
    )
    final_wav = cache_dir / f"{key}.wav"
    if final_wav.is_file() and final_wav.stat().st_size > 200:
        return final_wav, probe_duration(final_wav), key

    raw_wav = cache_dir / f"{key}.raw.wav"
    emotion_af = ""
    if seg_type == "sfx":
        cue = str(meta.get("sfx") or "chime")
        dur = float(meta.get("duration_sec") or 2.2)
        generate_sfx_cue(cue, raw_wav, duration_sec=dur)
    else:
        spoken_text = text.strip() or "..."
        tts.synthesize(spoken_text, raw_wav, voice=voice, speed=speed, emotion=emotion)
        if use_emotion_dsp:
            emotion_af = build_emotion_filter_chain(emotion, sample_rate=24000)

    _normalize_wav_segment(raw_wav, final_wav, extra_af=emotion_af)
    raw_wav.unlink(missing_ok=True)
    return final_wav, probe_duration(final_wav), key


def mix_and_export(
    segment_wavs: list[tuple[Path, int]],
    output_path: Path,
    work_dir: Path,
    ambience_id: str = "none",
    ambience_volume: float = 0.16,
    music_duck_db: float = -14.0,
    master_preset: str = "audiobook",
    lufs: float = -16.0,
    output_format: str = "mp3",
    bpm: int = 104,
) -> tuple[Path, float]:
    """
    Concatenate rendered segments with pauses, layer an optional ambience/music bed
    with FFmpeg sidechain auto-ducking, apply context EQ/compression + loudnorm,
    and export to MP3, WAV, or M4A.
    """
    if not has_ffmpeg():
        raise RuntimeError("FFmpeg / ffprobe is required for mixing and export.")
    if not segment_wavs:
        raise RuntimeError("No audio segments to mix.")

    work_dir.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Build FFmpeg concat list with generated silence gaps
    concat_entries: list[str] = []
    silence_cache: dict[int, Path] = {}
    for idx, (wav_path, pause_ms) in enumerate(segment_wavs):
        escaped = str(wav_path.resolve()).replace("'", "'\\''")
        concat_entries.append(f"file '{escaped}'")
        if pause_ms and pause_ms > 0 and idx < len(segment_wavs) - 1:
            rounded_ms = int(round(pause_ms / 50.0) * 50)
            rounded_ms = max(50, min(5000, rounded_ms))
            if rounded_ms not in silence_cache:
                sil_path = work_dir / f"sil_{rounded_ms}.wav"
                silence_cache[rounded_ms] = _create_silence_wav(sil_path, rounded_ms)
            sil_esc = str(silence_cache[rounded_ms].resolve()).replace("'", "'\\''")
            concat_entries.append(f"file '{sil_esc}'")

    concat_list_path = work_dir / "concat.txt"
    concat_list_path.write_text("\n".join(concat_entries), encoding="utf-8")

    voice_track = work_dir / "voice_track.wav"
    res = subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list_path),
            "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
            str(voice_track),
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg concat failed: {res.stderr[-300:]}")

    total_duration = probe_duration(voice_track) + 1.2
    bed_path = generate_ambience_bed(
        ambience_id,
        work_dir / "ambience_bed.wav",
        duration_sec=total_duration,
        bpm=bpm,
    )

    eq_chain = MASTER_FILTERS.get(master_preset, MASTER_FILTERS["clean"])
    target_lufs = max(-24.0, min(-11.0, float(lufs)))
    loudnorm = f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11"

    # Codec settings by requested format
    fmt = output_format.lower()
    if fmt == "wav":
        codec_args = ["-c:a", "pcm_s16le"]
    elif fmt in ("m4a", "m4b"):
        codec_args = ["-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
    else:
        fmt = "mp3"
        codec_args = ["-c:a", "libmp3lame", "-b:a", "192k"]

    if bed_path is not None and bed_path.is_file() and ambience_volume > 0.005:
        vol = max(0.01, min(0.85, float(ambience_volume)))
        # Convert ducking dB into sidechain ratio/threshold behavior
        ratio = max(2.0, min(10.0, abs(float(music_duck_db)) / 2.2))
        filter_complex = (
            f"[0:a]{eq_chain},asplit=2[vo_main][vo_sc];"
            f"[1:a]aresample=44100,aformat=channel_layouts=stereo,volume={vol:.3f}[bed_in];"
            f"[bed_in][vo_sc]sidechaincompress=threshold=0.03:ratio={ratio:.1f}:attack=25:release=320[bed_duck];"
            f"[vo_main][bed_duck]amix=inputs=2:duration=first:normalize=0,{loudnorm}[out]"
        )
        cmd = [
            "ffmpeg", "-y",
            "-i", str(voice_track),
            "-i", str(bed_path),
            "-filter_complex", filter_complex,
            "-map", "[out]",
            *codec_args,
            str(output_path),
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(voice_track),
            "-af", f"{eq_chain},{loudnorm}",
            *codec_args,
            str(output_path),
        ]

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg mastering failed: {res.stderr[-400:]}")

    return output_path, probe_duration(output_path)
