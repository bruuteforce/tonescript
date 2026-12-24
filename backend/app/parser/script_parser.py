import re
import uuid
from dataclasses import dataclass, field, asdict


DEFAULT_VOICE_CYCLE = [
    "en-us-neutral",
    "en-us-deep",
    "en-gb-crisp",
    "en-us-warm",
    "en-gb-calm",
    "en-us-bright",
]

SPEAKER_RE = re.compile(r"^([A-Z][A-Z0-9 .'\-]{0,28}):\s*(.+)$")
EMOTION_INLINE_RE = re.compile(r"^\(([a-zA-Z ]{2,24})\)\s*(.+)$")
TAG_SFX_RE = re.compile(r"^\[(?:SFX|SOUND|CUE):\s*([^\]]+)\]$", re.IGNORECASE)
TAG_MOOD_RE = re.compile(r"^\[MOOD:\s*([^\]]+)\]$", re.IGNORECASE)
TAG_META_RE = re.compile(r"^\[(Genre|BPM|Key|Style|Tempo|Voice):\s*([^\]]+)\]$", re.IGNORECASE)
SECTION_RE = re.compile(r"^\[((?:Verse|Chorus|Bridge|Intro|Outro|Pre-Chorus|Hook|Refrain)[^\]]*)\]$", re.IGNORECASE)
CHAPTER_RE = re.compile(r"^(?:Chapter|CHAPTER|Part|PART|Section)\s+\d+.*$")

KNOWN_SFX_ALIASES = {
    "rain": "rain",
    "storm": "rain",
    "drizzle": "rain",
    "thunder": "thunder",
    "lightning": "thunder",
    "boom": "thunder",
    "door": "door_knock",
    "door knock": "door_knock",
    "knock": "door_knock",
    "knocking": "door_knock",
    "footsteps": "footsteps",
    "steps": "footsteps",
    "walking": "footsteps",
    "chime": "chime",
    "bell": "chime",
    "intro chime": "chime",
    "wind": "wind",
    "breeze": "wind",
    "riser": "riser",
    "swell": "riser",
}

KNOWN_EMOTIONS = {
    "whispering": "whispering",
    "whisper": "whispering",
    "soft": "calm",
    "calm": "calm",
    "sad": "sad",
    "low": "low",
    "quiet": "low",
    "tense": "tense",
    "nervous": "tense",
    "urgent": "urgent",
    "angry": "urgent",
    "excited": "excited",
    "happy": "excited",
    "dramatic": "tense",
}


@dataclass
class ParsedSegment:
    id: str
    position: int
    seg_type: str  # speech | sfx | lyric | cue
    speaker: str
    section: str
    text: str
    voice: str
    emotion: str
    speed: float
    pause_after_ms: int
    meta_json: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _normalize_sfx(raw: str) -> str:
    low = raw.strip().lower()
    if low in KNOWN_SFX_ALIASES:
        return KNOWN_SFX_ALIASES[low]
    for key, val in KNOWN_SFX_ALIASES.items():
        if key in low:
            return val
    return "chime"


def _normalize_emotion(raw: str, fallback: str = "neutral") -> str:
    low = raw.strip().lower()
    return KNOWN_EMOTIONS.get(low, fallback)


def _pick_voice_for_speaker(
    speaker: str,
    assigned: dict[str, str],
    default_voice: str,
) -> str:
    key = speaker.upper().strip()
    if key in assigned:
        return assigned[key]
    if key in ("NARRATOR", "STORYTELLER"):
        assigned[key] = default_voice
        return default_voice
    # Pick a distinct voice not yet assigned when possible
    used = set(assigned.values())
    for candidate in DEFAULT_VOICE_CYCLE:
        if candidate not in used:
            assigned[key] = candidate
            return candidate
    idx = len(assigned) % len(DEFAULT_VOICE_CYCLE)
    assigned[key] = DEFAULT_VOICE_CYCLE[idx]
    return assigned[key]


def _chunk_long_paragraph(text: str, max_chars: int = 380) -> list[str]:
    clean = " ".join(text.split())
    if len(clean) <= max_chars:
        return [clean]
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    chunks: list[str] = []
    current = ""
    for sent in sentences:
        if not sent:
            continue
        if len(current) + len(sent) + 1 <= max_chars:
            current = f"{current} {sent}".strip()
        else:
            if current:
                chunks.append(current)
            current = sent
    if current:
        chunks.append(current)
    return chunks or [clean]


def parse_script(
    raw_text: str,
    context: str = "narration",
    default_voice: str = "en-us-warm",
    default_speed: float = 1.0,
    default_pause_ms: int = 400,
    max_segments: int = 400,
) -> tuple[list[ParsedSegment], dict]:
    """
    Parse raw user text into structured, editable timeline segments plus extracted metadata.
    """
    text = (raw_text or "").replace("\r\n", "\n").strip()
    if not text:
        return [], {}

    segments: list[ParsedSegment] = []
    extracted_meta: dict = {}
    speaker_voices: dict[str, str] = {}
    current_mood = "neutral"
    current_section = ""

    def push(
        seg_type: str,
        speaker: str,
        content: str,
        voice: str,
        emotion: str,
        speed: float,
        pause_ms: int,
        section: str = "",
        meta: dict | None = None,
    ) -> None:
        if len(segments) >= max_segments:
            return
        segments.append(
            ParsedSegment(
                id=f"seg_{uuid.uuid4().hex[:10]}",
                position=len(segments),
                seg_type=seg_type,
                speaker=speaker,
                section=section,
                text=content.strip(),
                voice=voice,
                emotion=emotion,
                speed=round(float(speed), 2),
                pause_after_ms=int(pause_ms),
                meta_json=meta or {},
            )
        )

    if context == "song":
        current_section = "Verse"
        for raw_line in text.split("\n"):
            line = raw_line.strip()
            if not line:
                continue
            meta_match = TAG_META_RE.match(line)
            if meta_match:
                k, v = meta_match.group(1).lower(), meta_match.group(2).strip()
                if k in ("bpm", "tempo"):
                    digits = re.findall(r"\d+", v)
                    if digits:
                        extracted_meta["bpm"] = max(60, min(180, int(digits[0])))
                elif k == "key":
                    extracted_meta["musical_key"] = v
                elif k in ("genre", "style"):
                    extracted_meta["genre"] = v
                continue
            sec_match = SECTION_RE.match(line)
            if sec_match:
                current_section = sec_match.group(1).strip()
                continue
            sfx_match = TAG_SFX_RE.match(line)
            if sfx_match:
                cue_name = _normalize_sfx(sfx_match.group(1))
                push("sfx", "FX", f"SFX: {sfx_match.group(1).strip()}", default_voice, "neutral", 1.0, 120, current_section, {"sfx": cue_name, "duration_sec": 2.2})
                continue
            is_chorus = "chorus" in current_section.lower() or "hook" in current_section.lower()
            push(
                "lyric",
                "VOCAL",
                line,
                default_voice,
                "excited" if is_chorus else "singing",
                min(1.35, default_speed * (1.04 if is_chorus else 0.98)),
                max(220, int(default_pause_ms * (0.85 if is_chorus else 1.0))),
                section=current_section,
            )
        return segments, extracted_meta

    if context in ("movie_drama", "podcast", "custom"):
        lines = text.split("\n")
        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                continue
            mood_match = TAG_MOOD_RE.match(line)
            if mood_match:
                current_mood = _normalize_emotion(mood_match.group(1), current_mood)
                extracted_meta["mood"] = mood_match.group(1).strip()
                continue
            meta_match = TAG_META_RE.match(line)
            if meta_match:
                k, v = meta_match.group(1).lower(), meta_match.group(2).strip()
                extracted_meta[k] = v
                continue
            sfx_match = TAG_SFX_RE.match(line)
            if sfx_match:
                raw_cue = sfx_match.group(1).strip()
                cue_name = _normalize_sfx(raw_cue)
                duration = 2.6 if cue_name in ("thunder", "rain", "wind", "riser") else 1.8
                push(
                    "sfx",
                    "FX",
                    raw_cue,
                    default_voice,
                    "neutral",
                    1.0,
                    180 if context == "movie_drama" else 140,
                    section=current_section,
                    meta={"sfx": cue_name, "duration_sec": duration},
                )
                continue
            if CHAPTER_RE.match(line):
                current_section = line
                push("speech", "NARRATOR", line, default_voice, "calm", default_speed * 0.94, max(650, default_pause_ms + 300), section=current_section)
                continue
            spk_match = SPEAKER_RE.match(line)
            if spk_match:
                speaker = spk_match.group(1).strip()
                spoken = spk_match.group(2).strip()
                emotion = current_mood
                emo_match = EMOTION_INLINE_RE.match(spoken)
                if emo_match:
                    emotion = _normalize_emotion(emo_match.group(1), current_mood)
                    spoken = emo_match.group(2).strip()
                voice = _pick_voice_for_speaker(speaker, speaker_voices, default_voice)
                for chunk in _chunk_long_paragraph(spoken):
                    push("speech", speaker, chunk, voice, emotion, default_speed, default_pause_ms, section=current_section)
                continue
            # Regular narrative line inside movie/podcast/custom
            voice = _pick_voice_for_speaker("NARRATOR", speaker_voices, default_voice)
            for chunk in _chunk_long_paragraph(line):
                push("speech", "NARRATOR", chunk, voice, current_mood, default_speed, default_pause_ms, section=current_section)
        return segments, extracted_meta

    # Default: narration / audiobook mode
    paragraphs = re.split(r"\n\s*\n", text)
    for para in paragraphs:
        clean_para = para.strip()
        if not clean_para:
            continue
        sfx_match = TAG_SFX_RE.match(clean_para)
        if sfx_match:
            raw_cue = sfx_match.group(1).strip()
            push("sfx", "FX", raw_cue, default_voice, "neutral", 1.0, 220, section=current_section, meta={"sfx": _normalize_sfx(raw_cue), "duration_sec": 2.2})
            continue
        if CHAPTER_RE.match(clean_para) or (len(clean_para) < 60 and clean_para.startswith("#")):
            heading = clean_para.lstrip("#").strip()
            current_section = heading
            push("speech", "NARRATOR", heading, default_voice, "calm", max(0.85, default_speed * 0.94), max(800, default_pause_ms + 320), section=current_section)
            continue
        for chunk in _chunk_long_paragraph(clean_para):
            push("speech", "NARRATOR", chunk, default_voice, "neutral", default_speed, default_pause_ms, section=current_section)

    return segments, extracted_meta
