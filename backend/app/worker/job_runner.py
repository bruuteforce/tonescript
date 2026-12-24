from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import tempfile
import traceback
from ..adapters.registry import get_registry
from ..core.config import get_settings
from ..core.db import SessionLocal, Project, Segment, RenderJob, utc_now
from ..core.storage import get_storage
from ..mixer.audio_mixer import render_single_segment, mix_and_export
from ..mixer.emotion_dsp import effective_pause_ms


_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tonescript-render")


def _append_log(job: RenderJob, msg: str) -> None:
    logs = list(job.logs_json or [])
    logs.append(f"[{utc_now().strftime('%H:%M:%S')}] {msg}")
    job.logs_json = logs[-80:]


def enqueue_render_job(job_id: str) -> None:
    _executor.submit(_run_render_job, job_id)


def _run_render_job(job_id: str) -> None:
    settings = get_settings()
    storage = get_storage()
    registry = get_registry()
    cache_dir = settings.data_dir / "cache" / "segments"

    with SessionLocal() as db:
        job = db.get(RenderJob, job_id)
        if not job:
            return
        project = db.get(Project, job.project_id)
        if not project:
            job.status = "failed"
            job.error_message = "Project not found."
            db.commit()
            return

        segments = (
            db.query(Segment)
            .filter(Segment.project_id == project.id, Segment.user_id == job.user_id)
            .order_by(Segment.position)
            .all()
        )

        if not segments:
            job.status = "failed"
            job.error_message = "Project has no segments. Analyze the script first."
            job.current_step = "Failed"
            db.commit()
            return

        job.status = "running"
        job.progress = 5
        job.current_step = "Selecting audio engine..."
        _append_log(job, f"Starting {project.context} render ({len(segments)} cues)")
        db.commit()

        work_dir = Path(tempfile.mkdtemp(prefix=f"ts_{job.id}_"))
        try:
            proj_cfg = dict(project.settings_json or {})
            out_fmt = (job.output_format or proj_cfg.get("format") or "mp3").lower()
            if out_fmt not in ("mp3", "wav", "m4a"):
                out_fmt = "mp3"

            # Optional Song mode via ACE-Step 1.5 when configured
            music_engine = registry.get_active_music() if project.context == "song" else None
            if project.context == "song" and music_engine is not None:
                job.current_step = "Generating song via ACE-Step 1.5..."
                job.progress = 25
                _append_log(job, f"Using music engine: {music_engine.display_name}")
                db.commit()

                lyrics = "\n".join(s.text for s in segments if s.seg_type in ("lyric", "speech"))
                raw_song = work_dir / "song_raw.wav"
                est_duration = max(25.0, min(240.0, len(lyrics.splitlines()) * 4.2))
                music_engine.generate_song(
                    lyrics=lyrics,
                    output_wav=raw_song,
                    genre=str(proj_cfg.get("genre") or "indie synth-pop"),
                    bpm=int(proj_cfg.get("bpm") or 110),
                    musical_key=str(proj_cfg.get("musical_key") or "A minor"),
                    duration_sec=est_duration,
                )
                out_local = work_dir / f"master.{out_fmt}"
                _, final_dur = mix_and_export(
                    segment_wavs=[(raw_song, 0)],
                    output_path=out_local,
                    work_dir=work_dir / "mix",
                    ambience_id="none",
                    ambience_volume=0.0,
                    master_preset=str(proj_cfg.get("master_preset") or "song"),
                    lufs=float(proj_cfg.get("lufs") or -14.0),
                    output_format=out_fmt,
                )
                job.engine_used = music_engine.display_name
            else:
                tts = registry.get_active_tts()
                job.engine_used = tts.display_name
                use_emotion_dsp = bool(proj_cfg.get("use_emotion_dsp", True))
                _append_log(
                    job,
                    f"Using TTS engine: {tts.display_name} (emotion_dsp={'on' if use_emotion_dsp else 'off'})",
                )
                db.commit()

                rendered_pairs: list[tuple[Path, int]] = []
                total = len(segments)
                for idx, seg in enumerate(segments):
                    job.current_step = f"Synthesizing cue {idx + 1} of {total} ({seg.speaker})..."
                    job.progress = 10 + int(((idx + 1) / total) * 62)
                    db.commit()

                    wav_path, dur, cache_key = render_single_segment(
                        tts=tts,
                        seg_type=seg.seg_type,
                        text=seg.text,
                        voice=seg.voice,
                        speed=seg.speed,
                        emotion=seg.emotion,
                        meta=dict(seg.meta_json or {}),
                        cache_dir=cache_dir,
                        use_emotion_dsp=use_emotion_dsp,
                    )
                    seg.duration_sec = dur
                    seg.cached_audio_key = cache_key
                    eff_gap = int(seg.pause_after_ms) if seg.seg_type == "sfx" else effective_pause_ms(int(seg.pause_after_ms), seg.emotion)
                    rendered_pairs.append((wav_path, eff_gap))
                db.commit()

                job.current_step = "Mixing ambience, auto-ducking & mastering..."
                job.progress = 82
                _append_log(
                    job,
                    f"Mastering preset={proj_cfg.get('master_preset', 'audiobook')}, ambience={proj_cfg.get('ambience', 'none')}, format={out_fmt}",
                )
                db.commit()

                out_local = work_dir / f"master.{out_fmt}"
                _, final_dur = mix_and_export(
                    segment_wavs=rendered_pairs,
                    output_path=out_local,
                    work_dir=work_dir / "mix",
                    ambience_id=str(proj_cfg.get("ambience") or "none"),
                    ambience_volume=float(proj_cfg.get("ambience_volume") if proj_cfg.get("ambience_volume") is not None else 0.16),
                    music_duck_db=float(proj_cfg.get("music_duck_db") if proj_cfg.get("music_duck_db") is not None else -14.0),
                    master_preset=str(proj_cfg.get("master_preset") or "audiobook"),
                    lufs=float(proj_cfg.get("lufs") or -16.0),
                    output_format=out_fmt,
                    bpm=int(proj_cfg.get("bpm") or 104),
                )

            storage_key = f"{job.user_id}/{project.id}/{job.id}.{out_fmt}"
            storage.save_file(storage_key, out_local)
            size_bytes = storage.resolve_path(storage_key).stat().st_size

            job.output_storage_key = storage_key
            job.output_format = out_fmt
            job.duration_sec = final_dur
            job.file_size_bytes = size_bytes
            job.progress = 100
            job.status = "completed"
            job.current_step = "Ready to play & export"
            _append_log(job, f"Completed {final_dur:.1f}s ({size_bytes // 1024} KB)")
            project.updated_at = utc_now()
            db.commit()
        except Exception as exc:
            job.status = "failed"
            job.error_message = str(exc)
            job.current_step = "Render failed"
            _append_log(job, f"Error: {exc}")
            traceback.print_exc()
            db.commit()
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
