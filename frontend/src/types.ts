export type ContextId = 'narration' | 'movie_drama' | 'podcast' | 'song' | 'custom';

export interface VoiceInfo {
  id: string;
  name: string;
  language: string;
  gender: string;
  style: string;
}

export interface ProjectSettings {
  voice: string;
  speed: number;
  pause_after_ms: number;
  ambience: string;
  ambience_volume: number;
  music_duck_db: number;
  master_preset: string;
  lufs: number;
  format: 'mp3' | 'wav' | 'm4a';
  bpm: number;
  musical_key: string;
  genre: string;
  use_emotion_dsp?: boolean;
}

export interface EmotionProfile {
  id: string;
  label: string;
  speed_mult: number;
  pause_mult: number;
  pitch_ratio: number;
  gain: number;
  ffmpeg_af: string;
  summary: string;
}

export interface ContextPreset {
  id: ContextId;
  name: string;
  tagline: string;
  description: string;
  defaults: ProjectSettings;
  sample_title: string;
  sample_script: string;
}

export interface NamedOption {
  id: string;
  name: string;
}

export interface PresetsPayload {
  contexts: ContextPreset[];
  ambience_beds: NamedOption[];
  sfx_cues: string[];
  master_presets: NamedOption[];
  voices: VoiceInfo[];
  emotion_profiles?: EmotionProfile[];
}

export interface EngineStatus {
  id: string;
  name: string;
  kind: 'tts' | 'music' | 'asr';
  available: boolean;
  active: boolean;
  license: string;
  notes: string;
}

export interface ASRLanguage {
  code: string;
  name: string;
}

export interface ASRStatus {
  available: boolean;
  active_engine: string | null;
  engine_name: string;
  license: string;
  notes: string;
  languages: ASRLanguage[];
  ffmpeg_available: boolean;
  max_audio_upload_mb: number;
  model_dir: string;
  cached_files: string[];
  disk_mb: number;
}

export interface TranscriptionSegment {
  start: number;
  end: number;
  text: string;
}

export interface TranscriptionResult {
  text: string;
  language: string | null;
  duration_sec: number;
  engine: string;
  segments: TranscriptionSegment[];
  srt: string;
  vtt: string;
}

export interface EnginesPayload {
  engines: EngineStatus[];
  ffmpeg_available: boolean;
  platform: string;
  python_version: string;
  auth_mode: string;
  storage_backend: string;
  database_type: string;
}

export interface KokoroVariant {
  id: 'int8' | 'fp16' | 'fp32';
  label: string;
  filename: string;
  url: string;
  model_bytes: number;
  total_mb: number;
  recommended_for: string;
}

export interface KokoroStatus {
  state: 'idle' | 'downloading' | 'verifying' | 'ready' | 'error';
  package_installed: boolean;
  installed_variant: 'int8' | 'fp16' | 'fp32' | null;
  installed_label: string | null;
  installed_files: string[];
  disk_mb: number;
  target_variant: string | null;
  current_file: string;
  progress: number;
  downloaded_bytes: number;
  total_bytes: number;
  error_message: string | null;
  model_dir: string;
  variants: KokoroVariant[];
}

export interface SegmentItem {
  id: string;
  position: number;
  seg_type: 'speech' | 'sfx' | 'lyric' | 'cue';
  speaker: string;
  section: string;
  text: string;
  voice: string;
  emotion: string;
  speed: number;
  pause_after_ms: number;
  duration_sec: number;
  meta_json: Record<string, unknown>;
}

export interface RenderJob {
  id: string;
  project_id: string;
  status: 'queued' | 'running' | 'completed' | 'failed';
  progress: number;
  current_step: string;
  output_format: string;
  audio_url: string | null;
  duration_sec: number;
  file_size_bytes: number;
  engine_used: string;
  error_message: string | null;
  logs: string[];
  created_at: string;
  updated_at: string;
}

export interface ProjectSummary {
  id: string;
  title: string;
  context: ContextId;
  segment_count: number;
  latest_job_status: string | null;
  latest_duration_sec: number;
  updated_at: string;
}

export interface ProjectDetail {
  id: string;
  title: string;
  context: ContextId;
  source_text: string;
  settings: ProjectSettings;
  segments: SegmentItem[];
  latest_job: RenderJob | null;
  created_at: string;
  updated_at: string;
}
