from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class ProjectSettings(BaseModel):
    voice: str = "en-us-warm"
    speed: float = Field(default=1.0, ge=0.6, le=1.6)
    pause_after_ms: int = Field(default=400, ge=0, le=5000)
    ambience: str = "none"
    ambience_volume: float = Field(default=0.16, ge=0.0, le=0.85)
    music_duck_db: float = Field(default=-14.0, ge=-30.0, le=-2.0)
    master_preset: str = "audiobook"
    lufs: float = Field(default=-16.0, ge=-24.0, le=-11.0)
    format: str = "mp3"
    bpm: int = Field(default=104, ge=60, le=180)
    musical_key: str = "C major"
    genre: str = "ambient acoustic"
    use_emotion_dsp: bool = True


class ProjectCreate(BaseModel):
    title: str = Field(default="Untitled Project", min_length=1, max_length=200)
    context: str = Field(default="narration")
    source_text: str = Field(default="")
    settings: dict[str, Any] | None = None


class ProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    context: str | None = None
    source_text: str | None = None
    settings: dict[str, Any] | None = None


class SegmentInput(BaseModel):
    id: str | None = None
    seg_type: str = "speech"
    speaker: str = "NARRATOR"
    section: str = ""
    text: str = ""
    voice: str = "en-us-warm"
    emotion: str = "neutral"
    speed: float = Field(default=1.0, ge=0.6, le=1.6)
    pause_after_ms: int = Field(default=400, ge=0, le=5000)
    meta_json: dict[str, Any] = Field(default_factory=dict)


class SegmentsBulkReplace(BaseModel):
    segments: list[SegmentInput]


class ParseRequest(BaseModel):
    source_text: str | None = None
    context: str | None = None
    settings: dict[str, Any] | None = None


class RenderRequest(BaseModel):
    output_format: str | None = None


class KokoroDownloadRequest(BaseModel):
    variant: str = Field(default="int8", description="One of: int8, fp16, fp32")


class SegmentResponse(BaseModel):
    id: str
    position: int
    seg_type: str
    speaker: str
    section: str
    text: str
    voice: str
    emotion: str
    speed: float
    pause_after_ms: int
    duration_sec: float
    meta_json: dict[str, Any]


class JobResponse(BaseModel):
    id: str
    project_id: str
    status: str
    progress: int
    current_step: str
    output_format: str
    audio_url: str | None
    duration_sec: float
    file_size_bytes: int
    engine_used: str
    error_message: str | None
    logs: list[str]
    created_at: datetime
    updated_at: datetime


class ProjectSummary(BaseModel):
    id: str
    title: str
    context: str
    segment_count: int
    latest_job_status: str | None
    latest_duration_sec: float
    updated_at: datetime


class ProjectDetail(BaseModel):
    id: str
    title: str
    context: str
    source_text: str
    settings: dict[str, Any]
    segments: list[SegmentResponse]
    latest_job: JobResponse | None
    created_at: datetime
    updated_at: datetime
