# ToneScript

**ToneScript** is a self-hosted, cloud-ready **context-aware text-to-audio studio**. Import any `.txt` or `.md` file, pick a context (**Narration**, **Movie / Drama**, **Podcast**, **Song**, or **Custom**), refine every line on an editable cue sheet, and export mastered `MP3`, `WAV`, or `M4A` audio.

Built to run cleanly on **Linux**, **Windows**, **Android (as an installable PWA)**, and **Raspberry Pi 5 (4GB)**—with clean boundaries so it can be extended to a multi-user hosted web app later without rewriting the core.

![ToneScript Architecture](docs/architecture.jpg)

---

## Features

- **Context-Aware Script Parser** (`backend/app/parser/script_parser.py`)
  - **Narration:** Splits chapters & paragraphs with natural breathing pauses.
  - **Movie / Drama:** Detects `SPEAKER:` dialogue, inline `(emotion)` tags, `[MOOD: ...]`, and `[SFX: rain|thunder|door_knock|footsteps|chime|wind|riser]` cues, assigning distinct voices per character.
  - **Podcast:** Multi-host conversation pacing with subtle lo-fi bed and broadcast compression.
  - **Song:** Parses `[Verse]`, `[Chorus]`, `[Bridge]`, `[Outro]`, plus `[Genre: ...]`, `[BPM: ...]`, and `[Key: ...]`.
  - **Custom:** Full manual control over voice, ambience, pacing, and mastering.
- **Editable Cue Sheet & Single-Line Preview:** Tweak text, speaker, voice, emotion, speed, and pause gaps, reorder/add/delete cues, and preview individual lines before committing to a full render.
- **FFmpeg Mastering Pipeline** (`backend/app/mixer/audio_mixer.py`): Per-segment audio caching, procedural royalty-free ambience beds & SFX cues, `sidechaincompress` auto-ducking under speech, context EQ/reverb presets, `loudnorm` loudness normalization, and `MP3`/`WAV`/`M4A` export.
- **Pluggable Audio Engines & In-App Kokoro Downloader** (`backend/app/adapters/`):
  - **Kokoro-82M (`kokoro-onnx`, Apache 2.0):** One-click download right inside **Engines & Diagnostics**—choose **INT8** (~115 MB, great for Raspberry Pi 5 4GB), **FP16** (~196 MB, balanced), or **FP32** (~337 MB, full quality). 54 voices incl. English & Hindi.
  - **eSpeak NG (built-in fallback):** Zero-download local speech synthesis so ToneScript works immediately out of the box.
  - **ACE-Step 1.5 (MIT, optional remote/GPU):** Set `TONESCRIPT_ACESTEP_API_URL` to route Song mode to full AI singing and music generation.
- **Dictate & Audio to Script (TinyASR, Apache 2.0)** (`backend/app/adapters/tinyasr_stt.py`): Record your microphone or upload audio (`.wav`, `.mp3`, `.m4a`, `.ogg`, `.webm`) to transcribe offline across 20+ preset languages (incl. Hindi, Marathi, Tamil, Telugu, Gujarati, Bengali, Punjabi, Urdu) with word-level timestamps and one-click **SRT/VTT** copy. Downloads ~32–38 MB per language pack on first use into `models/tinyasr/`.
- **PWA Frontend** (`frontend/`): React + TypeScript + Vite + Vanilla CSS studio interface with Web Audio API waveform scrubbing, projects drawer, and one-click Diagnostics JSON export.

---

## Quick Start

### Option 1: Pre-built Docker Image via GHCR *(recommended)*

No cloning or local build needed on Linux, Windows, or Raspberry Pi 5 (`linux/amd64` + `linux/arm64`):

```bash
curl -fsSLO https://raw.githubusercontent.com/bruuteforce/tonescript/main/docker-compose.yml
docker compose up -d
```

Open `http://localhost:8000` (or `http://<your-pi-ip>:8000` from Android / another LAN device).

To update later:
```bash
docker compose pull && docker compose up -d
```

To build locally from source instead:
```bash
docker compose -f docker-compose.dev.yml up --build
```

### Option 2: Native Scripts

**Linux / macOS / Raspberry Pi 5:**
```bash
sudo apt-get install -y ffmpeg espeak-ng
chmod +x scripts/start.sh
./scripts/start.sh
```

**Windows (PowerShell):**
Install `ffmpeg` and `espeak-ng`, then run:
```powershell
.\scripts\start.ps1
```

### Option 3: Install on Android (PWA)
Open `http://<your-pc-or-pi-ip>:8000` in Chrome/Edge on Android and tap **Install app / Add to Home screen**.

---

## Upgrading to Neural Voices (Kokoro-82M)

- **In Docker:** `kokoro-onnx` is already pre-installed. Open the **Engine Diagnostics** button in the top bar, pick **INT8 / FP16 / FP32**, and click **Download**.
- **Native installs:** install the optional runtime once, then use the same in-app downloader:
  ```bash
  .venv/bin/pip install -r backend/requirements-kokoro.txt
  ```

Models are downloaded once into `models/kokoro/`, verified automatically, and run **100% offline** afterward.

---

## Extending from Self-Hosted to Hosted Live Web App

| Layer | Self-Hosted Default | Hosted Cloud Upgrade |
| :--- | :--- | :--- |
| **Auth** (`core/auth.py`) | `TONESCRIPT_AUTH_MODE=none` (`user_id="local"`) | Swap in JWT / OAuth / Firebase Auth |
| **Database** (`core/db.py`) | SQLite (`data/tonescript.db`) | Set `TONESCRIPT_DATABASE_URL` to Postgres |
| **Storage** (`core/storage.py`) | `LocalStorageBackend` (`data/storage/<user_id>/...`) | Add S3 / R2 / Cloud Storage implementation |
| **Worker** (`worker/job_runner.py`) | In-process `ThreadPoolExecutor` | Replace `enqueue_render_job()` with queue + GPU workers |
| **AI Engines** (`adapters/`) | Local Kokoro / eSpeak + optional ACE-Step URL | Route Song/Movie tiers to on-demand GPU workers |
