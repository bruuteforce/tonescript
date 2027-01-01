import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .schemas import (
    JobResponse,
    KokoroDownloadRequest,
    ParseRequest,
    ProjectCreate,
    ProjectDetail,
    ProjectSummary,
    ProjectUpdate,
    RenderRequest,
    SegmentResponse,
    SegmentsBulkReplace,
)
from ..adapters.kokoro_manager import get_kokoro_manager
from ..adapters.registry import get_registry
from ..core.auth import CurrentUser, get_current_user
from ..core.config import get_settings
from ..core.db import Project, RenderJob, Segment, get_db, utc_now
from ..core.storage import get_storage
from ..mixer.audio_mixer import has_ffmpeg, render_single_segment
from ..mixer.emotion_dsp import list_emotion_profiles
from ..parser.script_parser import parse_script
from ..worker.job_runner import enqueue_render_job


router = APIRouter(prefix="/api")


def _load_presets() -> dict:
    settings = get_settings()
    if settings.presets_path.is_file():
        return json.loads(settings.presets_path.read_text(encoding="utf-8"))
    return {"contexts": [], "ambience_beds": [], "sfx_cues": [], "master_presets": []}


def _context_defaults(context_id: str) -> dict:
    presets = _load_presets()
    for ctx in presets.get("contexts", []):
        if ctx["id"] == context_id:
            return dict(ctx.get("defaults", {}))
    return {
        "voice": "en-us-warm",
        "speed": 1.0,
        "pause_after_ms": 400,
        "ambience": "none",
        "ambience_volume": 0.16,
        "music_duck_db": -14,
        "master_preset": "audiobook",
        "lufs": -16,
        "format": "mp3",
        "bpm": 100,
        "musical_key": "C major",
        "genre": "ambient",
        "use_emotion_dsp": True,
    }


def _to_segment_response(seg: Segment) -> SegmentResponse:
    return SegmentResponse(
        id=seg.id,
        position=seg.position,
        seg_type=seg.seg_type,
        speaker=seg.speaker,
        section=seg.section,
        text=seg.text,
        voice=seg.voice,
        emotion=seg.emotion,
        speed=seg.speed,
        pause_after_ms=seg.pause_after_ms,
        duration_sec=seg.duration_sec,
        meta_json=dict(seg.meta_json or {}),
    )


def _to_job_response(job: RenderJob) -> JobResponse:
    storage = get_storage()
    audio_url = storage.public_url(job.output_storage_key) if job.output_storage_key else None
    return JobResponse(
        id=job.id,
        project_id=job.project_id,
        status=job.status,
        progress=job.progress,
        current_step=job.current_step,
        output_format=job.output_format,
        audio_url=audio_url,
        duration_sec=job.duration_sec,
        file_size_bytes=job.file_size_bytes,
        engine_used=job.engine_used,
        error_message=job.error_message,
        logs=list(job.logs_json or []),
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _get_user_project(db: Session, project_id: str, user_id: str) -> Project:
    proj = (
        db.query(Project)
        .filter(Project.id == project_id, Project.user_id == user_id)
        .first()
    )
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return proj


@router.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "auth_mode": settings.auth_mode,
        "storage_backend": settings.storage_backend,
    }


@router.get("/presets")
def get_presets():
    registry = get_registry()
    data = _load_presets()
    data["voices"] = [v.to_dict() for v in registry.list_voices()]
    data["emotion_profiles"] = list_emotion_profiles()
    return data


@router.get("/engines")
def get_engines():
    settings = get_settings()
    registry = get_registry()
    return {
        "engines": [e.to_dict() for e in registry.status_report()],
        "ffmpeg_available": has_ffmpeg(),
        "platform": f"{platform.system()} {platform.machine()}",
        "python_version": platform.python_version(),
        "auth_mode": settings.auth_mode,
        "storage_backend": settings.storage_backend,
        "database_type": "sqlite" if settings.resolved_database_url.startswith("sqlite") else "postgres",
    }


@router.get("/projects", response_model=list[ProjectSummary])
def list_projects(
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    projects = (
        db.query(Project)
        .filter(Project.user_id == user.user_id)
        .order_by(Project.updated_at.desc())
        .all()
    )
    result: list[ProjectSummary] = []
    for p in projects:
        latest = p.jobs[0] if p.jobs else None
        result.append(
            ProjectSummary(
                id=p.id,
                title=p.title,
                context=p.context,
                segment_count=len(p.segments),
                latest_job_status=latest.status if latest else None,
                latest_duration_sec=latest.duration_sec if latest else 0.0,
                updated_at=p.updated_at,
            )
        )
    return result


@router.post("/projects", response_model=ProjectDetail, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    merged_settings = _context_defaults(payload.context)
    if payload.settings:
        merged_settings.update(payload.settings)

    proj = Project(
        id=f"proj_{uuid.uuid4().hex[:10]}",
        user_id=user.user_id,
        title=payload.title.strip(),
        context=payload.context,
        source_text=payload.source_text,
        settings_json=merged_settings,
    )
    db.add(proj)
    db.commit()
    db.refresh(proj)
    return ProjectDetail(
        id=proj.id,
        title=proj.title,
        context=proj.context,
        source_text=proj.source_text,
        settings=dict(proj.settings_json or {}),
        segments=[],
        latest_job=None,
        created_at=proj.created_at,
        updated_at=proj.updated_at,
    )


@router.get("/projects/{project_id}", response_model=ProjectDetail)
def get_project(
    project_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proj = _get_user_project(db, project_id, user.user_id)
    latest = proj.jobs[0] if proj.jobs else None
    return ProjectDetail(
        id=proj.id,
        title=proj.title,
        context=proj.context,
        source_text=proj.source_text,
        settings=dict(proj.settings_json or {}),
        segments=[_to_segment_response(s) for s in proj.segments],
        latest_job=_to_job_response(latest) if latest else None,
        created_at=proj.created_at,
        updated_at=proj.updated_at,
    )


@router.patch("/projects/{project_id}", response_model=ProjectDetail)
@router.post("/projects/{project_id}/update", response_model=ProjectDetail)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proj = _get_user_project(db, project_id, user.user_id)
    if payload.title is not None:
        proj.title = payload.title.strip()
    if payload.context is not None:
        proj.context = payload.context
    if payload.source_text is not None:
        if len(payload.source_text) > get_settings().max_script_chars:
            raise HTTPException(status_code=413, detail="Script exceeds maximum allowed length.")
        proj.source_text = payload.source_text
    if payload.settings is not None:
        updated = dict(proj.settings_json or {})
        updated.update(payload.settings)
        proj.settings_json = updated
    proj.updated_at = utc_now()
    db.commit()
    db.refresh(proj)
    latest = proj.jobs[0] if proj.jobs else None
    return ProjectDetail(
        id=proj.id,
        title=proj.title,
        context=proj.context,
        source_text=proj.source_text,
        settings=dict(proj.settings_json or {}),
        segments=[_to_segment_response(s) for s in proj.segments],
        latest_job=_to_job_response(latest) if latest else None,
        created_at=proj.created_at,
        updated_at=proj.updated_at,
    )


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proj = _get_user_project(db, project_id, user.user_id)
    get_storage().delete_prefix(f"{user.user_id}/{project_id}")
    db.delete(proj)
    db.commit()


@router.post("/projects/{project_id}/upload", response_model=ProjectDetail)
async def upload_script_file(
    project_id: str,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    proj = _get_user_project(db, project_id, user.user_id)
    raw = await file.read()
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 5 MB limit.")
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        decoded = raw.decode("latin-1", errors="replace")

    proj.source_text = decoded[: settings.max_script_chars]
    if file.filename and (proj.title.startswith("Untitled") or not proj.title.strip()):
        proj.title = file.filename.rsplit(".", 1)[0][:120]
    proj.updated_at = utc_now()
    db.commit()
    db.refresh(proj)
    latest = proj.jobs[0] if proj.jobs else None
    return ProjectDetail(
        id=proj.id,
        title=proj.title,
        context=proj.context,
        source_text=proj.source_text,
        settings=dict(proj.settings_json or {}),
        segments=[_to_segment_response(s) for s in proj.segments],
        latest_job=_to_job_response(latest) if latest else None,
        created_at=proj.created_at,
        updated_at=proj.updated_at,
    )


@router.post("/projects/{project_id}/parse", response_model=ProjectDetail)
def parse_project_script(
    project_id: str,
    payload: ParseRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    proj = _get_user_project(db, project_id, user.user_id)

    if payload.context:
        proj.context = payload.context
    if payload.source_text is not None:
        proj.source_text = payload.source_text[: settings.max_script_chars]
    merged = _context_defaults(proj.context)
    merged.update(dict(proj.settings_json or {}))
    if payload.settings:
        merged.update(payload.settings)

    parsed, extracted_meta = parse_script(
        raw_text=proj.source_text,
        context=proj.context,
        default_voice=str(merged.get("voice") or "en-us-warm"),
        default_speed=float(merged.get("speed") or 1.0),
        default_pause_ms=int(merged.get("pause_after_ms") if merged.get("pause_after_ms") is not None else 400),
        max_segments=settings.max_segments,
    )
    if not parsed:
        raise HTTPException(status_code=400, detail="Script text is empty. Add some text before analyzing.")

    if "bpm" in extracted_meta:
        merged["bpm"] = extracted_meta["bpm"]
    if "musical_key" in extracted_meta:
        merged["musical_key"] = extracted_meta["musical_key"]
    if "genre" in extracted_meta:
        merged["genre"] = extracted_meta["genre"]
    proj.settings_json = merged

    db.query(Segment).filter(Segment.project_id == proj.id, Segment.user_id == user.user_id).delete()
    for p_seg in parsed:
        db.add(
            Segment(
                id=p_seg.id,
                project_id=proj.id,
                user_id=user.user_id,
                position=p_seg.position,
                seg_type=p_seg.seg_type,
                speaker=p_seg.speaker,
                section=p_seg.section,
                text=p_seg.text,
                voice=p_seg.voice,
                emotion=p_seg.emotion,
                speed=p_seg.speed,
                pause_after_ms=p_seg.pause_after_ms,
                meta_json=p_seg.meta_json,
            )
        )
    proj.updated_at = utc_now()
    db.commit()
    db.refresh(proj)

    latest = proj.jobs[0] if proj.jobs else None
    return ProjectDetail(
        id=proj.id,
        title=proj.title,
        context=proj.context,
        source_text=proj.source_text,
        settings=dict(proj.settings_json or {}),
        segments=[_to_segment_response(s) for s in proj.segments],
        latest_job=_to_job_response(latest) if latest else None,
        created_at=proj.created_at,
        updated_at=proj.updated_at,
    )


@router.put("/projects/{project_id}/segments", response_model=list[SegmentResponse])
@router.post("/projects/{project_id}/segments/save", response_model=list[SegmentResponse])
def replace_segments(
    project_id: str,
    payload: SegmentsBulkReplace,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proj = _get_user_project(db, project_id, user.user_id)
    db.query(Segment).filter(Segment.project_id == proj.id, Segment.user_id == user.user_id).delete()

    created: list[Segment] = []
    for idx, item in enumerate(payload.segments):
        seg = Segment(
            id=item.id or f"seg_{uuid.uuid4().hex[:10]}",
            project_id=proj.id,
            user_id=user.user_id,
            position=idx,
            seg_type=item.seg_type,
            speaker=item.speaker.strip() or "NARRATOR",
            section=item.section,
            text=item.text,
            voice=item.voice,
            emotion=item.emotion,
            speed=item.speed,
            pause_after_ms=item.pause_after_ms,
            meta_json=item.meta_json,
        )
        db.add(seg)
        created.append(seg)
    proj.updated_at = utc_now()
    db.commit()
    return [_to_segment_response(s) for s in created]


@router.post("/projects/{project_id}/segments/{segment_id}/preview")
def preview_segment(
    project_id: str,
    segment_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proj = _get_user_project(db, project_id, user.user_id)
    seg = (
        db.query(Segment)
        .filter(Segment.id == segment_id, Segment.project_id == proj.id, Segment.user_id == user.user_id)
        .first()
    )
    if not seg:
        raise HTTPException(status_code=404, detail="Segment not found")

    settings = get_settings()
    tts = get_registry().get_active_tts()
    use_emotion_dsp = bool(dict(proj.settings_json or {}).get("use_emotion_dsp", True))
    wav_path, dur, cache_key = render_single_segment(
        tts=tts,
        seg_type=seg.seg_type,
        text=seg.text,
        voice=seg.voice,
        speed=seg.speed,
        emotion=seg.emotion,
        meta=dict(seg.meta_json or {}),
        cache_dir=settings.data_dir / "cache" / "segments",
        use_emotion_dsp=use_emotion_dsp,
    )
    seg.duration_sec = dur
    seg.cached_audio_key = cache_key
    db.commit()
    return FileResponse(wav_path, media_type="audio/wav", filename=f"{seg.id}.wav")


@router.post("/projects/{project_id}/render", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
def start_render(
    project_id: str,
    payload: RenderRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proj = _get_user_project(db, project_id, user.user_id)
    if not proj.segments:
        raise HTTPException(status_code=400, detail="Analyze your script into cues before rendering.")

    fmt = (payload.output_format or proj.settings_json.get("format") or "mp3").lower()
    if fmt not in ("mp3", "wav", "m4a"):
        fmt = "mp3"

    job = RenderJob(
        id=f"job_{uuid.uuid4().hex[:10]}",
        project_id=proj.id,
        user_id=user.user_id,
        status="queued",
        progress=0,
        current_step="Queued for render",
        output_format=fmt,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    enqueue_render_job(job.id)
    return _to_job_response(job)


@router.get("/jobs/{job_id}", response_model=JobResponse)
def get_job(
    job_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = (
        db.query(RenderJob)
        .filter(RenderJob.id == job_id, RenderJob.user_id == user.user_id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return _to_job_response(job)


@router.get("/media/{storage_key:path}")
def serve_media(
    storage_key: str,
    user: CurrentUser = Depends(get_current_user),
):
    settings = get_settings()
    clean_key = storage_key.lstrip("/")
    if settings.auth_mode != "none" and not clean_key.startswith(f"{user.user_id}/"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    storage = get_storage()
    if not storage.exists(clean_key):
        raise HTTPException(status_code=404, detail="Audio file not found")
    target = storage.resolve_path(clean_key)
    ext = target.suffix.lower()
    media_type = {
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".m4b": "audio/mp4",
    }.get(ext, "application/octet-stream")
    return FileResponse(target, media_type=media_type, filename=target.name)


@router.get("/models/kokoro/status")
def get_kokoro_status():
    return get_kokoro_manager().get_status()


@router.post("/models/kokoro/download", status_code=status.HTTP_202_ACCEPTED)
def start_kokoro_download(payload: KokoroDownloadRequest):
    try:
        return get_kokoro_manager().start_download(payload.variant)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.delete("/models/kokoro")
@router.post("/models/kokoro/remove")
def remove_kokoro_models():
    try:
        return get_kokoro_manager().remove_models()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("/asr/status")
def get_asr_status():
    registry = get_registry()
    tinyasr = registry.asr_engines["tinyasr"]
    cache = tinyasr.cache_info()  # type: ignore[attr-defined]
    return {
        "available": tinyasr.is_available(),
        "active_engine": tinyasr.engine_id if tinyasr.is_available() else None,
        "engine_name": tinyasr.display_name,
        "license": tinyasr.license_name,
        "notes": tinyasr.availability_note(),
        "languages": tinyasr.list_languages(),
        "ffmpeg_available": has_ffmpeg(),
        "max_audio_upload_mb": round(get_settings().max_audio_upload_bytes / (1024 * 1024), 1),
        **cache,
    }


@router.post("/asr/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    language: str = Form(default="en"),
    keywords: str = Form(default=""),
):
    settings = get_settings()
    try:
        asr = get_registry().get_active_asr()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))

    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
    if len(raw) > settings.max_audio_upload_bytes:
        max_mb = int(settings.max_audio_upload_bytes / (1024 * 1024))
        raise HTTPException(status_code=413, detail=f"Audio file exceeds {max_mb} MB limit.")

    work_dir = Path(tempfile.mkdtemp(prefix="ts_asr_"))
    try:
        suffix = Path(file.filename or "audio.webm").suffix.lower() or ".webm"
        if len(suffix) > 10 or not suffix.startswith("."):
            suffix = ".webm"
        src_path = work_dir / f"input{suffix}"
        src_path.write_bytes(raw)

        # Normalize any browser/user audio format to 16 kHz mono -16 LUFS WAV for reliable TinyASR VAD
        target_wav = src_path
        if has_ffmpeg():
            norm_wav = work_dir / "input_16k.wav"
            cmd = [
                "ffmpeg", "-y", "-i", str(src_path),
                "-vn", "-ac", "1", "-ar", "16000",
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-c:a", "pcm_s16le",
                str(norm_wav),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            if proc.returncode != 0:
                raise HTTPException(
                    status_code=400,
                    detail="Could not decode audio file. Please upload WAV, MP3, M4A, OGG, or WebM.",
                )
            target_wav = norm_wav

        kw_list = [k.strip() for k in keywords.split(",") if k.strip()]
        result = asr.transcribe(target_wav, language=language, keywords=kw_list)
        return result.to_dict()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Transcription failed: {exc}")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


@router.delete("/models/tinyasr")
@router.post("/models/tinyasr/remove")
def remove_tinyasr_models():
    tinyasr = get_registry().asr_engines["tinyasr"]
    cache = tinyasr.clear_cache()  # type: ignore[attr-defined]
    return {"status": "cleared", **cache}


