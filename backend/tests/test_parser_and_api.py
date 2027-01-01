from pathlib import Path
import sys
import time
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.parser.script_parser import parse_script  # noqa: E402
from app.main import app  # noqa: E402


def test_parse_narration():
    segs, _ = parse_script("Chapter 1: Dawn\n\nThe sun rose over the valley.\n\nBirds stirred in the pines.", context="narration")
    assert len(segs) == 3
    assert segs[0].section == "Chapter 1: Dawn"
    assert all(s.speaker == "NARRATOR" for s in segs)


def test_parse_movie_drama_speakers_and_sfx():
    script = (
        "[MOOD: tense]\n"
        "[SFX: thunder]\n"
        "ARIA: (whispering) Did you hear that?\n"
        "MARCUS: Stay back."
    )
    segs, meta = parse_script(script, context="movie_drama")
    assert meta.get("mood") == "tense"
    assert segs[0].seg_type == "sfx"
    assert segs[0].meta_json["sfx"] == "thunder"
    assert segs[1].speaker == "ARIA"
    assert segs[1].emotion == "whispering"
    assert segs[2].speaker == "MARCUS"
    # Distinct voices assigned automatically
    assert segs[1].voice != segs[2].voice


def test_parse_song_metadata_and_sections():
    script = (
        "[Genre: indie synth-pop]\n"
        "[BPM: 118]\n"
        "[Key: A minor]\n"
        "[Verse 1]\n"
        "Walking under copper lights\n"
        "[Chorus]\n"
        "Turn the static into gold"
    )
    segs, meta = parse_script(script, context="song")
    assert meta["bpm"] == 118
    assert meta["musical_key"] == "A minor"
    assert meta["genre"] == "indie synth-pop"
    assert len(segs) == 2
    assert segs[0].section == "Verse 1"
    assert segs[1].section == "Chorus"
    assert segs[1].seg_type == "lyric"


def test_api_end_to_end_parse_preview_and_render(tmp_path, monkeypatch):
    monkeypatch.setenv("TONESCRIPT_DATA_DIR", str(tmp_path))
    with TestClient(app) as client:
        assert client.get("/api/health").json()["status"] == "ok"

        presets = client.get("/api/presets").json()
        assert len(presets["contexts"]) >= 5

        engines = client.get("/api/engines").json()
        assert engines["ffmpeg_available"] is True

        created = client.post(
            "/api/projects",
            json={
                "title": "Test Drama",
                "context": "movie_drama",
                "source_text": "[SFX: chime]\nARIA: (calm) Hello from ToneScript.\nMARCUS: Ready to roll.",
            },
        )
        assert created.status_code == 201
        proj_id = created.json()["id"]

        parsed = client.post(f"/api/projects/{proj_id}/parse", json={})
        assert parsed.status_code == 200
        segs = parsed.json()["segments"]
        assert len(segs) == 3

        # Single cue preview
        preview = client.post(f"/api/projects/{proj_id}/segments/{segs[0]['id']}/preview")
        assert preview.status_code == 200
        assert preview.headers["content-type"].startswith("audio/wav")
        assert len(preview.content) > 1000

        # Full render with FFmpeg mastering + ambience auto-ducking
        render = client.post(f"/api/projects/{proj_id}/render", json={"output_format": "mp3"})
        assert render.status_code == 202
        job_id = render.json()["id"]

        final_job = None
        for _ in range(40):
            r = client.get(f"/api/jobs/{job_id}")
            assert r.status_code == 200
            final_job = r.json()
            if final_job["status"] in ("completed", "failed"):
                break
            time.sleep(0.25)

        assert final_job is not None
        assert final_job["status"] == "completed", final_job.get("error_message")
        assert final_job["audio_url"] is not None
        assert final_job["duration_sec"] > 1.0

        media = client.get(final_job["audio_url"])
        assert media.status_code == 200
        assert len(media.content) > 2000


def test_kokoro_status_and_validation(tmp_path, monkeypatch):
    from app.adapters.kokoro_manager import detect_installed_variant, KOKORO_VARIANTS

    # Empty dir detects no variant
    assert detect_installed_variant(tmp_path) is None

    # Fake valid-size voices + int8 file detects int8
    (tmp_path / "voices-v1.0.bin").write_bytes(b"0" * 1_500_000)
    (tmp_path / KOKORO_VARIANTS["int8"].filename).write_bytes(b"0" * 11_000_000)
    found = detect_installed_variant(tmp_path)
    assert found is not None and found.id == "int8"

    with TestClient(app) as client:
        st = client.get("/api/models/kokoro/status")
        assert st.status_code == 200
        data = st.json()
        assert len(data["variants"]) == 3
        assert {v["id"] for v in data["variants"]} == {"int8", "fp16", "fp32"}

        bad = client.post("/api/models/kokoro/download", json={"variant": "unknown"})
        assert bad.status_code == 400


def test_emotion_dsp_profiles_and_ffmpeg_filters(tmp_path):
    from app.mixer.emotion_dsp import (
        EMOTION_PROFILES,
        build_emotion_filter_chain,
        effective_pause_ms,
        effective_speed,
    )
    from app.mixer.audio_mixer import _normalize_wav_segment, segment_cache_key
    from app.mixer.ambience import generate_sfx_cue

    # Speed and gap math checks
    assert effective_speed(1.0, "sad") < 1.0
    assert effective_speed(1.0, "urgent") > 1.0
    assert effective_pause_ms(400, "sad") > 400
    assert effective_pause_ms(400, "urgent") < 400
    assert effective_pause_ms(0, "sad") == 0

    # Cache key changes when DSP toggle changes
    k_on = segment_cache_key("kokoro", "speech", "hi", "en-us-warm", 1.0, "sad", {}, use_emotion_dsp=True)
    k_off = segment_cache_key("kokoro", "speech", "hi", "en-us-warm", 1.0, "sad", {}, use_emotion_dsp=False)
    assert k_on != k_off

    # Every emotion FFmpeg filter chain runs cleanly on a real WAV
    src = tmp_path / "src.wav"
    generate_sfx_cue("chime", src, duration_sec=0.8)
    for emotion in EMOTION_PROFILES:
        af = build_emotion_filter_chain(emotion, sample_rate=24000)
        dst = tmp_path / f"{emotion}.wav"
        _normalize_wav_segment(src, dst, extra_af=af)
        assert dst.is_file() and dst.stat().st_size > 1000

    with TestClient(app) as client:
        presets = client.get("/api/presets").json()
        assert "emotion_profiles" in presets
        assert len(presets["emotion_profiles"]) == len(EMOTION_PROFILES)


def test_asr_status_and_transcribe(tmp_path):
    from app.adapters.tinyasr_stt import is_tinyasr_installed

    with TestClient(app) as client:
        st = client.get("/api/asr/status")
        assert st.status_code == 200
        data = st.json()
        assert "languages" in data and any(l["code"] == "hi" for l in data["languages"])

        engines = client.get("/api/engines").json()
        assert any(e["id"] == "tinyasr" and e["kind"] == "asr" for e in engines["engines"])

        if not is_tinyasr_installed():
            return

        # Synthesize a real short WAV via espeak-ng and transcribe through /api/asr/transcribe
        import subprocess
        wav_path = tmp_path / "dictate.wav"
        subprocess.run(
            ["espeak-ng", "-v", "en-us+f3", "-s", "145", "-a", "160", "-w", str(wav_path), "Hello world, testing offline dictation."],
            check=True,
        )
        with wav_path.open("rb") as fh:
            resp = client.post(
                "/api/asr/transcribe",
                files={"file": ("dictate.wav", fh, "audio/wav")},
                data={"language": "en", "keywords": "dictation"},
            )
        assert resp.status_code == 200, resp.text
        tx = resp.json()
        assert tx["engine"] == "tinyasr"
        assert tx["duration_sec"] > 0.5
        assert isinstance(tx["text"], str) and len(tx["text"].strip()) > 0
        assert isinstance(tx["segments"], list) and len(tx["segments"]) >= 1
        assert "-->" in tx["srt"]
        assert "WEBVTT" in tx["vtt"]



