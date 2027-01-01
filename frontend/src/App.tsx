import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  ArrowDown,
  ArrowUp,
  AudioLines,
  BookOpen,
  Clapperboard,
  FolderOpen,
  Loader2,
  Mic,
  Music,
  Play,
  Plus,
  Save,
  SlidersHorizontal,
  Sparkles,
  Square,
  Trash2,
  Upload,
  Wand2,
} from 'lucide-react';
import { api } from './api';
import { AudioInputModal } from './components/AudioInputModal';
import { DiagnosticsModal } from './components/DiagnosticsModal';
import { ProjectsDrawer } from './components/ProjectsDrawer';
import { WaveformPlayer } from './components/WaveformPlayer';
import type {
  ContextId,
  ContextPreset,
  EnginesPayload,
  PresetsPayload,
  ProjectDetail,
  ProjectSettings,
  ProjectSummary,
  RenderJob,
  SegmentItem,
} from './types';

const EMOTION_OPTIONS = [
  'neutral',
  'calm',
  'tense',
  'urgent',
  'whispering',
  'sad',
  'low',
  'excited',
  'singing',
];

function contextIcon(id: ContextId) {
  switch (id) {
    case 'narration':
      return <BookOpen size={16} />;
    case 'movie_drama':
      return <Clapperboard size={16} />;
    case 'podcast':
      return <Mic size={16} />;
    case 'song':
      return <Music size={16} />;
    default:
      return <SlidersHorizontal size={16} />;
  }
}

export default function App() {
  const [presets, setPresets] = useState<PresetsPayload | null>(null);
  const [engines, setEngines] = useState<EnginesPayload | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [project, setProject] = useState<ProjectDetail | null>(null);

  const [title, setTitle] = useState('');
  const [context, setContext] = useState<ContextId>('movie_drama');
  const [sourceText, setSourceText] = useState('');
  const [settings, setSettings] = useState<ProjectSettings | null>(null);
  const [segments, setSegments] = useState<SegmentItem[]>([]);
  const [dirtySegments, setDirtySegments] = useState(false);

  const [activeJob, setActiveJob] = useState<RenderJob | null>(null);
  const [busyAction, setBusyAction] = useState<'loading' | 'parse' | 'save' | 'render' | null>('loading');
  const [previewingId, setPreviewingId] = useState<string | null>(null);
  const previewAudioRef = useRef<HTMLAudioElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [diagOpen, setDiagOpen] = useState(false);
  const [audioModalOpen, setAudioModalOpen] = useState(false);
  const [toast, setToast] = useState<{ text: string; isError?: boolean } | null>(null);

  const showToast = useCallback((text: string, isError = false) => {
    setToast({ text, isError });
    window.setTimeout(() => {
      setToast((curr) => (curr?.text === text ? null : curr));
    }, 3400);
  }, []);

  const hydrateProject = useCallback((detail: ProjectDetail) => {
    setProject(detail);
    setTitle(detail.title);
    setContext(detail.context);
    setSourceText(detail.source_text);
    setSettings(detail.settings);
    setSegments(detail.segments);
    setActiveJob(detail.latest_job);
    setDirtySegments(false);
  }, []);

  const refreshProjects = useCallback(async () => {
    const list = await api.listProjects();
    setProjects(list);
    return list;
  }, []);

  // Initial bootstrap: presets, engines, and load or create first demo project
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [presetsData, enginesData, list] = await Promise.all([
          api.getPresets(),
          api.getEngines(),
          api.listProjects(),
        ]);
        if (cancelled) return;
        setPresets(presetsData);
        setEngines(enginesData);
        setProjects(list);

        if (list.length > 0) {
          const detail = await api.getProject(list[0].id);
          if (!cancelled) hydrateProject(detail);
        } else {
          const starter =
            presetsData.contexts.find((c) => c.id === 'movie_drama') || presetsData.contexts[0];
          const created = await api.createProject({
            title: starter.sample_title,
            context: starter.id,
            source_text: starter.sample_script,
            settings: starter.defaults,
          });
          const parsed = await api.parseScript(created.id, {
            source_text: starter.sample_script,
            context: starter.id,
            settings: starter.defaults,
          });
          if (!cancelled) {
            hydrateProject(parsed);
            await refreshProjects();
          }
        }
      } catch (err) {
        if (!cancelled) {
          showToast(err instanceof Error ? err.message : 'Failed to connect to ToneScript engine.', true);
        }
      } finally {
        if (!cancelled) setBusyAction(null);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [hydrateProject, refreshProjects, showToast]);

  // Poll active render job until finished
  useEffect(() => {
    if (!activeJob || (activeJob.status !== 'queued' && activeJob.status !== 'running')) return;
    const timer = window.setInterval(async () => {
      try {
        const updated = await api.getJob(activeJob.id);
        setActiveJob(updated);
        if (updated.status === 'completed' || updated.status === 'failed') {
          await refreshProjects();
          if (updated.status === 'completed') {
            showToast(`Master mix ready (${updated.duration_sec.toFixed(1)}s ${updated.output_format.toUpperCase()})`);
          }
        }
      } catch {
        // Ignore transient poll glitches
      }
    }, 650);
    return () => window.clearInterval(timer);
  }, [activeJob, refreshProjects, showToast]);

  const activePreset: ContextPreset | undefined = useMemo(
    () => presets?.contexts.find((c) => c.id === context),
    [presets, context],
  );

  const emotionProfileMap = useMemo(() => {
    const map = new Map<string, NonNullable<PresetsPayload['emotion_profiles']>[number]>();
    for (const prof of presets?.emotion_profiles ?? []) {
      map.set(prof.id, prof);
    }
    return map;
  }, [presets]);

  const activeTtsEngine = useMemo(
    () => engines?.engines.find((e) => e.kind === 'tts' && e.active),
    [engines],
  );

  const aceStepAvailable = useMemo(
    () => engines?.engines.some((e) => e.id === 'acestep' && e.available) ?? false,
    [engines],
  );

  const wordCount = useMemo(() => {
    const trimmed = sourceText.trim();
    return trimmed ? trimmed.split(/\s+/).length : 0;
  }, [sourceText]);

  const uniqueSpeakers = useMemo(
    () => new Set(segments.filter((s) => s.seg_type !== 'sfx').map((s) => s.speaker)).size,
    [segments],
  );

  const estDurationSec = useMemo(() => {
    if (!segments.length) return Math.round(wordCount / 2.45);
    let total = 0;
    for (const seg of segments) {
      if (seg.duration_sec > 0) {
        total += seg.duration_sec;
      } else if (seg.seg_type === 'sfx') {
        total += Number(seg.meta_json?.duration_sec ?? 2.2);
      } else {
        const words = seg.text.trim() ? seg.text.trim().split(/\s+/).length : 0;
        total += words / (2.45 * (seg.speed || 1));
      }
      total += (seg.pause_after_ms || 0) / 1000;
    }
    return Math.round(total);
  }, [segments, wordCount]);

  const handleSelectContext = async (nextId: ContextId) => {
    setContext(nextId);
    const preset = presets?.contexts.find((c) => c.id === nextId);
    if (!preset) return;
    const nextSettings = { ...preset.defaults };
    setSettings(nextSettings);
    if (project) {
      try {
        await api.updateProject(project.id, { context: nextId, settings: nextSettings });
      } catch {
        // Non-blocking save
      }
    }
  };

  const handleLoadSample = () => {
    if (!activePreset) return;
    setTitle(activePreset.sample_title);
    setSourceText(activePreset.sample_script);
    setSettings({ ...activePreset.defaults });
    showToast(`Loaded "${activePreset.name}" sample script`);
  };

  const handleFileUpload = async (file: File) => {
    if (!project) return;
    try {
      const updated = await api.uploadFile(project.id, file);
      setTitle(updated.title);
      setSourceText(updated.source_text);
      showToast(`Imported ${file.name}`);
      await refreshProjects();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Upload failed', true);
    }
  };

  const handleTitleBlur = async () => {
    if (!project || !title.trim() || title === project.title) return;
    try {
      const updated = await api.updateProject(project.id, { title: title.trim() });
      setProject(updated);
      await refreshProjects();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not rename project', true);
    }
  };

  const updateSetting = <K extends keyof ProjectSettings>(key: K, value: ProjectSettings[K]) => {
    setSettings((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  const handleAnalyze = async () => {
    if (!project || !settings) return;
    if (!sourceText.trim()) {
      showToast('Add text or load a sample script first.', true);
      return;
    }
    setBusyAction('parse');
    try {
      await api.updateProject(project.id, { title: title.trim() || project.title });
      const parsed = await api.parseScript(project.id, {
        source_text: sourceText,
        context,
        settings,
      });
      hydrateProject(parsed);
      await refreshProjects();
      showToast(`Parsed ${parsed.segments.length} cues for ${activePreset?.name ?? context}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to parse script', true);
    } finally {
      setBusyAction(null);
    }
  };

  const handleSaveSegments = async (silent = false) => {
    if (!project) return;
    setBusyAction('save');
    try {
      if (settings) {
        await api.updateProject(project.id, {
          title: title.trim() || project.title,
          context,
          source_text: sourceText,
          settings,
        });
      }
      const saved = await api.saveSegments(project.id, segments);
      setSegments(saved);
      setDirtySegments(false);
      if (!silent) showToast('Timeline & settings saved');
      await refreshProjects();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to save changes', true);
    } finally {
      setBusyAction(null);
    }
  };

  const handleRender = async () => {
    if (!project || !settings) return;
    if (segments.length === 0) {
      showToast('Click "Analyze into Cues" first.', true);
      return;
    }
    setBusyAction('render');
    try {
      await api.updateProject(project.id, {
        title: title.trim() || project.title,
        context,
        source_text: sourceText,
        settings,
      });
      if (dirtySegments) {
        const saved = await api.saveSegments(project.id, segments);
        setSegments(saved);
        setDirtySegments(false);
      }
      const job = await api.startRender(project.id, settings.format);
      setActiveJob(job);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not start render', true);
    } finally {
      setBusyAction(null);
    }
  };

  const handlePreviewCue = async (seg: SegmentItem) => {
    if (!project) return;
    if (previewingId === seg.id && previewAudioRef.current) {
      previewAudioRef.current.pause();
      previewAudioRef.current = null;
      setPreviewingId(null);
      return;
    }
    if (previewAudioRef.current) {
      previewAudioRef.current.pause();
      previewAudioRef.current = null;
    }

    setPreviewingId(seg.id);
    try {
      if (dirtySegments) {
        await api.saveSegments(project.id, segments);
        setDirtySegments(false);
      }
      const res = await fetch(api.previewSegmentUrl(project.id, seg.id), { method: 'POST' });
      if (!res.ok) throw new Error('Preview failed');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      previewAudioRef.current = audio;
      audio.onended = () => {
        URL.revokeObjectURL(url);
        setPreviewingId(null);
      };
      audio.onerror = () => {
        URL.revokeObjectURL(url);
        setPreviewingId(null);
      };
      await audio.play();
    } catch (err) {
      setPreviewingId(null);
      showToast(err instanceof Error ? err.message : 'Cue preview failed', true);
    }
  };

  const mutateSegment = (id: string, patch: Partial<SegmentItem>) => {
    setSegments((prev) => prev.map((s) => (s.id === id ? { ...s, ...patch } : s)));
    setDirtySegments(true);
  };

  const moveSegment = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= segments.length) return;
    setSegments((prev) => {
      const next = [...prev];
      const [item] = next.splice(idx, 1);
      next.splice(target, 0, item);
      return next.map((s, i) => ({ ...s, position: i }));
    });
    setDirtySegments(true);
  };

  const deleteSegment = (id: string) => {
    setSegments((prev) => prev.filter((s) => s.id !== id).map((s, i) => ({ ...s, position: i })));
    setDirtySegments(true);
  };

  const addCue = (type: 'speech' | 'sfx') => {
    const defaultVoice = settings?.voice ?? 'en-us-warm';
    const next: SegmentItem = {
      id: `seg_new_${Date.now()}`,
      position: segments.length,
      seg_type: type,
      speaker: type === 'sfx' ? 'FX' : context === 'song' ? 'VOCAL' : 'NARRATOR',
      section: '',
      text: type === 'sfx' ? 'chime' : 'Add your new line here.',
      voice: defaultVoice,
      emotion: 'neutral',
      speed: settings?.speed ?? 1.0,
      pause_after_ms: type === 'sfx' ? 180 : settings?.pause_after_ms ?? 400,
      duration_sec: 0,
      meta_json: type === 'sfx' ? { sfx: 'chime', duration_sec: 2.0 } : {},
    };
    setSegments((prev) => [...prev, next]);
    setDirtySegments(true);
  };

  const handleSelectProject = async (id: string) => {
    try {
      const detail = await api.getProject(id);
      hydrateProject(detail);
      setDrawerOpen(false);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to load project', true);
    }
  };

  const handleCreateProject = async () => {
    const preset = presets?.contexts.find((c) => c.id === 'narration') || presets?.contexts[0];
    if (!preset) return;
    try {
      const created = await api.createProject({
        title: `Untitled ${preset.name}`,
        context: preset.id,
        source_text: '',
        settings: preset.defaults,
      });
      hydrateProject(created);
      await refreshProjects();
      setDrawerOpen(false);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to create project', true);
    }
  };

  const handleDeleteProject = async (id: string) => {
    try {
      await api.deleteProject(id);
      const list = await refreshProjects();
      if (project?.id === id && list.length > 0) {
        const detail = await api.getProject(list[0].id);
        hydrateProject(detail);
      }
      showToast('Project deleted');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to delete project', true);
    }
  };

  const isRendering = activeJob?.status === 'queued' || activeJob?.status === 'running';

  return (
    <div className="studio-shell">
      <header className="studio-header">
        <div className="header-left">
          <div className="brand-mark">
            <img src="/icon.svg" alt="" className="brand-logo" />
            <span>ToneScript</span>
          </div>
          <button
            id="open-projects-btn"
            className="btn btn-ghost btn-sm"
            onClick={() => setDrawerOpen(true)}
            aria-label="Open saved projects"
          >
            <FolderOpen size={15} />
            Projects
          </button>
          <input
            id="project-title-input"
            className="project-title-input"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            onBlur={handleTitleBlur}
            aria-label="Project title"
            placeholder="Project title"
          />
        </div>

        <div className="header-right">
          <button
            id="open-diagnostics-btn"
            className="engine-chip"
            onClick={() => setDiagOpen(true)}
            aria-label="View audio engines and diagnostics"
          >
            <span className={`status-dot ${activeTtsEngine?.id === 'kokoro' ? '' : 'warn'}`} />
            <span className="engine-label">
              {activeTtsEngine ? activeTtsEngine.name : 'No TTS engine'}
            </span>
            <Activity size={13} />
          </button>
        </div>
      </header>

      <main className="studio-workspace">
        {/* LEFT PANE: Script & Context Director */}
        <section className="pane" aria-label="Script and Context Director">
          <div className="pane-scroll">
            <div>
              <h1 className="sr-only">ToneScript Context-Aware Audio Studio</h1>
              <div className="section-label">
                <span>1. Audio Context</span>
                <span>{activePreset?.tagline}</span>
              </div>
              <div className="context-tabs" role="tablist" aria-label="Audio context modes">
                {presets?.contexts.map((ctx) => (
                  <button
                    key={ctx.id}
                    id={`context-tab-${ctx.id}`}
                    role="tab"
                    aria-selected={context === ctx.id}
                    className={`context-tab ${context === ctx.id ? 'active' : ''}`}
                    onClick={() => handleSelectContext(ctx.id)}
                  >
                    {contextIcon(ctx.id)}
                    <span>{ctx.name}</span>
                  </button>
                ))}
              </div>
              {activePreset && <p className="context-hint">{activePreset.description}</p>}
            </div>

            <div className="script-deck">
              <div className="script-toolbar">
                <span className="script-toolbar-title">2. Script / Text Source</span>
                <div className="script-toolbar-actions">
                  <button
                    id="open-dictate-btn"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setAudioModalOpen(true)}
                    disabled={!project}
                    title="Record microphone or transcribe an audio file offline with TinyASR"
                  >
                    <Mic size={13} />
                    Dictate
                  </button>
                  <button id="load-sample-btn" className="btn btn-ghost btn-sm" onClick={handleLoadSample}>
                    <Sparkles size={13} />
                    Load Sample
                  </button>
                  <button
                    id="upload-script-btn"
                    className="btn btn-secondary btn-sm"
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Upload size={13} />
                    Import .txt
                  </button>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".txt,.md,.srt,.text"
                    className="hidden-input"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (file) void handleFileUpload(file);
                      e.target.value = '';
                    }}
                  />
                </div>
              </div>
              <textarea
                id="script-editor"
                className="script-textarea"
                value={sourceText}
                onChange={(e) => setSourceText(e.target.value)}
                placeholder="Paste your story, screenplay, podcast draft, or lyrics here—or click Load Sample."
                spellCheck={false}
              />
              <div className="script-footer">
                <span>
                  {wordCount} words · est. ~{estDurationSec}s
                </span>
                <span>
                  {context === 'movie_drama'
                    ? 'Tip: SPEAKER: (emotion) line · [SFX: thunder]'
                    : context === 'song'
                      ? 'Tip: [Verse], [Chorus], [BPM: 112], [Key: A minor]'
                      : 'Tip: blank lines create natural pauses'}
                </span>
              </div>
            </div>

            {settings && (
              <div className="controls-deck">
                <div className="section-label" style={{ marginBottom: 0 }}>
                  <span>3. Director &amp; Mixing Controls</span>
                </div>

                {context === 'song' && (
                  <>
                    {!aceStepAvailable && (
                      <div className="song-banner">
                        Local preview mode: synthesizes rhythmic vocals over a procedural synth beat. Set{' '}
                        <code style={{ fontFamily: 'var(--font-mono)' }}>TONESCRIPT_ACESTEP_API_URL</code> to switch to full AI singing with ACE-Step 1.5.
                      </div>
                    )}
                    <div className="control-grid-3">
                      <div className="field">
                        <label htmlFor="song-genre">Genre</label>
                        <input
                          id="song-genre"
                          className="text-input"
                          value={settings.genre}
                          onChange={(e) => updateSetting('genre', e.target.value)}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="song-bpm">
                          BPM <span className="field-value">{settings.bpm}</span>
                        </label>
                        <input
                          id="song-bpm"
                          type="range"
                          min={72}
                          max={150}
                          value={settings.bpm}
                          onChange={(e) => updateSetting('bpm', Number(e.target.value))}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="song-key">Musical Key</label>
                        <input
                          id="song-key"
                          className="text-input"
                          value={settings.musical_key}
                          onChange={(e) => updateSetting('musical_key', e.target.value)}
                        />
                      </div>
                    </div>
                  </>
                )}

                <div className="control-grid">
                  <div className="field">
                    <label htmlFor="ctrl-voice">Default Voice</label>
                    <select
                      id="ctrl-voice"
                      className="select-input"
                      value={settings.voice}
                      onChange={(e) => updateSetting('voice', e.target.value)}
                    >
                      {presets?.voices.map((v) => (
                        <option key={v.id} value={v.id}>
                          {v.name} ({v.language})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="field">
                    <label htmlFor="ctrl-ambience">Ambience / Music Bed</label>
                    <select
                      id="ctrl-ambience"
                      className="select-input"
                      value={settings.ambience}
                      onChange={(e) => updateSetting('ambience', e.target.value)}
                    >
                      {presets?.ambience_beds.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="field">
                    <label htmlFor="ctrl-speed">
                      Base Pace <span className="field-value">{settings.speed.toFixed(2)}×</span>
                    </label>
                    <input
                      id="ctrl-speed"
                      type="range"
                      min={0.7}
                      max={1.4}
                      step={0.02}
                      value={settings.speed}
                      onChange={(e) => updateSetting('speed', Number(e.target.value))}
                    />
                  </div>

                  <div className="field">
                    <label htmlFor="ctrl-pause">
                      Pause Between Cues <span className="field-value">{settings.pause_after_ms}ms</span>
                    </label>
                    <input
                      id="ctrl-pause"
                      type="range"
                      min={100}
                      max={1200}
                      step={20}
                      value={settings.pause_after_ms}
                      onChange={(e) => updateSetting('pause_after_ms', Number(e.target.value))}
                    />
                  </div>

                  <div className="field">
                    <label htmlFor="ctrl-bed-vol">
                      Bed Level <span className="field-value">{Math.round(settings.ambience_volume * 100)}%</span>
                    </label>
                    <input
                      id="ctrl-bed-vol"
                      type="range"
                      min={0}
                      max={0.65}
                      step={0.02}
                      value={settings.ambience_volume}
                      onChange={(e) => updateSetting('ambience_volume', Number(e.target.value))}
                    />
                  </div>

                  <div className="field">
                    <label htmlFor="ctrl-master">Mastering Preset</label>
                    <select
                      id="ctrl-master"
                      className="select-input"
                      value={settings.master_preset}
                      onChange={(e) => updateSetting('master_preset', e.target.value)}
                    >
                      {presets?.master_presets.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="field">
                  <label>Output Format</label>
                  <div className="format-pills" role="group" aria-label="Export audio format">
                    {(['mp3', 'wav', 'm4a'] as const).map((fmt) => (
                      <button
                        key={fmt}
                        className={`format-pill ${settings.format === fmt ? 'active' : ''}`}
                        onClick={() => updateSetting('format', fmt)}
                      >
                        {fmt}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="dsp-toggle-row">
                  <div className="dsp-toggle-info">
                    <span className="dsp-toggle-title">Emotion DSP Shaping</span>
                    <span className="dsp-toggle-sub">
                      Applies per-emotion EQ, pitch, compression &amp; gain via FFmpeg on top of pacing changes
                    </span>
                  </div>
                  <button
                    id="toggle-emotion-dsp"
                    type="button"
                    role="switch"
                    aria-checked={settings.use_emotion_dsp !== false}
                    className={`switch-btn ${settings.use_emotion_dsp !== false ? 'on' : ''}`}
                    onClick={() => updateSetting('use_emotion_dsp', settings.use_emotion_dsp === false)}
                  >
                    <span className="switch-knob" />
                  </button>
                </div>

                <button
                  id="analyze-script-btn"
                  className="btn btn-primary"
                  style={{ width: '100%', padding: '10px 14px' }}
                  onClick={handleAnalyze}
                  disabled={busyAction !== null || isRendering}
                >
                  {busyAction === 'parse' ? <Loader2 size={15} className="spin" /> : <Wand2 size={15} />}
                  Analyze into Cues
                </button>
              </div>
            )}
          </div>
        </section>

        {/* RIGHT PANE: Editable Cue Timeline */}
        <section className="pane" aria-label="Editable Audio Cue Sheet">
          <div className="cue-header">
            <div className="cue-header-info">
              <h2 className="cue-header-title">Cue Sheet &amp; Timeline</h2>
              <span className="cue-header-meta">
                {segments.length} cues · {uniqueSpeakers} {uniqueSpeakers === 1 ? 'voice' : 'voices'} · est. ~{estDurationSec}s
                {dirtySegments ? ' · unsaved edits' : ''}
              </span>
            </div>

            <div className="cue-header-actions">
              <button className="btn btn-ghost btn-sm" onClick={() => addCue('speech')} disabled={!project}>
                <Plus size={13} />
                Line
              </button>
              <button className="btn btn-ghost btn-sm" onClick={() => addCue('sfx')} disabled={!project}>
                <Plus size={13} />
                SFX
              </button>
              {dirtySegments && (
                <button
                  id="save-cues-btn"
                  className="btn btn-secondary btn-sm"
                  onClick={() => handleSaveSegments(false)}
                  disabled={busyAction === 'save'}
                >
                  <Save size={13} />
                  Save
                </button>
              )}
              <button
                id="render-audio-btn"
                className="btn btn-primary btn-sm"
                onClick={handleRender}
                disabled={segments.length === 0 || isRendering || busyAction === 'render'}
              >
                {isRendering || busyAction === 'render' ? (
                  <Loader2 size={14} className="spin" />
                ) : (
                  <AudioLines size={14} />
                )}
                {isRendering ? 'Rendering…' : 'Render Audio'}
              </button>
            </div>
          </div>

          {segments.length === 0 ? (
            <div className="empty-timeline">
              <div className="empty-icon-wrap">
                <AudioLines size={24} />
              </div>
              <h3>No cues yet</h3>
              <p>
                Pick a context like <strong>Narration</strong>, <strong>Movie / Drama</strong>, or{' '}
                <strong>Song</strong> on the left, then click <strong>Analyze into Cues</strong> to
                build an editable timeline before rendering.
              </p>
            </div>
          ) : (
            <div className="cue-list">
              {segments.map((seg, idx) => (
                <article
                  key={seg.id}
                  className={`cue-row ${seg.seg_type === 'sfx' ? 'is-sfx' : ''} ${previewingId === seg.id ? 'is-previewing' : ''}`}
                >
                  <div className="cue-play-col">
                    <button
                      className={`cue-play-btn ${previewingId === seg.id ? 'active' : ''}`}
                      onClick={() => handlePreviewCue(seg)}
                      aria-label={previewingId === seg.id ? 'Stop preview' : `Preview cue ${idx + 1}`}
                      title="Preview this cue"
                    >
                      {previewingId === seg.id ? (
                        <Square size={11} fill="currentColor" />
                      ) : (
                        <Play size={12} fill="currentColor" style={{ marginLeft: 1 }} />
                      )}
                    </button>
                    <span className="cue-index">{String(idx + 1).padStart(2, '0')}</span>
                  </div>

                  <div className="cue-body">
                    <div className="cue-top-row">
                      <div className="cue-badges">
                        <span className={`cue-type-tag ${seg.seg_type}`}>{seg.seg_type}</span>
                        <input
                          className="cue-speaker-input"
                          value={seg.speaker}
                          onChange={(e) => mutateSegment(seg.id, { speaker: e.target.value })}
                          aria-label={`Speaker for cue ${idx + 1}`}
                        />
                        {seg.section && <span className="cue-section-tag">{seg.section}</span>}
                      </div>

                      <div className="cue-row-actions">
                        <button
                          className="btn btn-ghost btn-icon"
                          onClick={() => moveSegment(idx, -1)}
                          disabled={idx === 0}
                          aria-label="Move cue up"
                        >
                          <ArrowUp size={13} />
                        </button>
                        <button
                          className="btn btn-ghost btn-icon"
                          onClick={() => moveSegment(idx, 1)}
                          disabled={idx === segments.length - 1}
                          aria-label="Move cue down"
                        >
                          <ArrowDown size={13} />
                        </button>
                        <button
                          className="btn btn-danger-ghost btn-icon"
                          onClick={() => deleteSegment(seg.id)}
                          aria-label="Delete cue"
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>

                    {seg.seg_type === 'sfx' ? (
                      <div className="cue-params">
                        <select
                          className="cue-mini-select"
                          value={String(seg.meta_json?.sfx ?? 'chime')}
                          onChange={(e) =>
                            mutateSegment(seg.id, {
                              text: e.target.value,
                              meta_json: { ...seg.meta_json, sfx: e.target.value },
                            })
                          }
                          aria-label="Sound effect type"
                        >
                          {(presets?.sfx_cues ?? ['chime', 'rain', 'thunder']).map((cue) => (
                            <option key={cue} value={cue}>
                              SFX: {cue.replace('_', ' ')}
                            </option>
                          ))}
                        </select>
                        <span className="cue-mini-num">
                          dur
                          <input
                            type="number"
                            min={0.6}
                            max={10}
                            step={0.2}
                            value={Number(seg.meta_json?.duration_sec ?? 2.2)}
                            onChange={(e) =>
                              mutateSegment(seg.id, {
                                meta_json: {
                                  ...seg.meta_json,
                                  duration_sec: Math.max(0.6, Math.min(10, Number(e.target.value) || 2.0)),
                                },
                              })
                            }
                          />
                          s
                        </span>
                        <span className="cue-mini-num">
                          gap
                          <input
                            type="number"
                            min={0}
                            max={4000}
                            step={50}
                            value={seg.pause_after_ms}
                            onChange={(e) =>
                              mutateSegment(seg.id, { pause_after_ms: Math.max(0, Number(e.target.value) || 0) })
                            }
                          />
                          ms
                        </span>
                        {seg.duration_sec > 0 && <span className="cue-dur">{seg.duration_sec.toFixed(1)}s</span>}
                      </div>
                    ) : (
                      <>
                        <textarea
                          className="cue-text-input"
                          rows={Math.max(1, Math.min(4, Math.ceil(seg.text.length / 76)))}
                          value={seg.text}
                          onChange={(e) => mutateSegment(seg.id, { text: e.target.value })}
                          aria-label={`Text for cue ${idx + 1}`}
                        />
                          {(() => {
                            const prof = emotionProfileMap.get(seg.emotion);
                            const spdMult = prof?.speed_mult ?? 1;
                            const gapMult = prof?.pause_mult ?? 1;
                            const effSpeed = Math.round(Math.max(0.6, Math.min(1.6, seg.speed * spdMult)) * 100) / 100;
                            const effGap =
                              seg.pause_after_ms > 0
                                ? Math.round(Math.max(50, Math.min(5000, seg.pause_after_ms * gapMult)))
                                : 0;
                            const spdChanged = Math.abs(effSpeed - seg.speed) >= 0.01;
                            const gapChanged = Math.abs(effGap - seg.pause_after_ms) >= 5;
                            const dspOn = settings?.use_emotion_dsp !== false;
                            const showHint = seg.emotion !== 'neutral' || spdChanged || gapChanged;

                            return (
                              <>
                                <div className="cue-params">
                                  <select
                                    className="cue-mini-select"
                                    value={seg.voice}
                                    onChange={(e) => mutateSegment(seg.id, { voice: e.target.value })}
                                    aria-label="Voice"
                                  >
                                    {presets?.voices.map((v) => (
                                      <option key={v.id} value={v.id}>
                                        {v.name}
                                      </option>
                                    ))}
                                  </select>
                                  <select
                                    className="cue-mini-select"
                                    value={seg.emotion}
                                    onChange={(e) => mutateSegment(seg.id, { emotion: e.target.value })}
                                    aria-label="Emotion"
                                    title={prof?.summary}
                                  >
                                    {EMOTION_OPTIONS.map((em) => (
                                      <option key={em} value={em}>
                                        {em}
                                      </option>
                                    ))}
                                  </select>
                                  <span
                                    className="cue-mini-num"
                                    title={
                                      spdChanged
                                        ? `Emotion "${seg.emotion}" adjusts speed: ${seg.speed.toFixed(2)}× × ${spdMult.toFixed(2)} = ${effSpeed.toFixed(2)}×`
                                        : 'Playback speed multiplier'
                                    }
                                  >
                                    spd
                                    <input
                                      type="number"
                                      min={0.6}
                                      max={1.6}
                                      step={0.05}
                                      value={seg.speed}
                                      onChange={(e) =>
                                        mutateSegment(seg.id, {
                                          speed: Math.max(0.6, Math.min(1.6, Number(e.target.value) || 1.0)),
                                        })
                                      }
                                    />
                                    ×
                                    {spdChanged && (
                                      <span className="cue-eff-badge">→{effSpeed.toFixed(2)}×</span>
                                    )}
                                  </span>
                                  <span
                                    className="cue-mini-num"
                                    title={
                                      gapChanged
                                        ? `Emotion "${seg.emotion}" adjusts pause gap: ${seg.pause_after_ms}ms × ${gapMult.toFixed(2)} = ${effGap}ms`
                                        : 'Pause after this cue'
                                    }
                                  >
                                    gap
                                    <input
                                      type="number"
                                      min={0}
                                      max={4000}
                                      step={50}
                                      value={seg.pause_after_ms}
                                      onChange={(e) =>
                                        mutateSegment(seg.id, { pause_after_ms: Math.max(0, Number(e.target.value) || 0) })
                                      }
                                    />
                                    ms
                                    {gapChanged && (
                                      <span className="cue-eff-badge">→{effGap}ms</span>
                                    )}
                                  </span>
                                  {seg.duration_sec > 0 && <span className="cue-dur">{seg.duration_sec.toFixed(1)}s</span>}
                                </div>

                                {showHint && prof && (
                                  <div className="cue-emotion-hint">
                                    <span className="cue-emotion-name">{seg.emotion}:</span>
                                    <span>
                                      spd {seg.speed.toFixed(2)}× → <strong>{effSpeed.toFixed(2)}×</strong>
                                    </span>
                                    <span className="hint-sep">·</span>
                                    <span>
                                      gap {seg.pause_after_ms} → <strong>{effGap}ms</strong>
                                    </span>
                                    <span className="hint-sep">·</span>
                                    <span>{dspOn ? prof.summary : 'DSP off (pacing only)'}</span>
                                  </div>
                                )}
                              </>
                            );
                          })()}
                      </>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </main>

      <WaveformPlayer job={activeJob} projectTitle={title} />

      <ProjectsDrawer
        open={drawerOpen}
        projects={projects}
        activeProjectId={project?.id ?? null}
        onSelect={handleSelectProject}
        onCreateNew={handleCreateProject}
        onDelete={handleDeleteProject}
        onClose={() => setDrawerOpen(false)}
      />

      <DiagnosticsModal
        open={diagOpen}
        engines={engines}
        onClose={() => setDiagOpen(false)}
        onEnginesChanged={async () => {
          const nextEngines = await api.getEngines();
          setEngines(nextEngines);
        }}
      />

      <AudioInputModal
        open={audioModalOpen}
        onClose={() => setAudioModalOpen(false)}
        onEngineUpdated={async () => {
          const nextEngines = await api.getEngines();
          setEngines(nextEngines);
        }}
        onApplyText={async (text, mode, analyzeImmediately) => {
          const nextSource =
            mode === 'replace' || !sourceText.trim()
              ? text
              : `${sourceText.trim()}\n\n${text}`;
          setSourceText(nextSource);
          if (project) {
            try {
              await api.updateProject(project.id, { source_text: nextSource });
            } catch {
              // Non-blocking save
            }
          }
          if (analyzeImmediately && project && settings) {
            setBusyAction('parse');
            try {
              const parsed = await api.parseScript(project.id, {
                source_text: nextSource,
                context,
                settings,
              });
              hydrateProject(parsed);
              await refreshProjects();
              showToast(`Transcribed & parsed ${parsed.segments.length} cues`);
            } catch (err) {
              showToast(err instanceof Error ? err.message : 'Failed to parse transcript', true);
            } finally {
              setBusyAction(null);
            }
          } else {
            showToast(mode === 'replace' ? 'Transcript replaced script' : 'Transcript appended to script');
          }
        }}
      />

      {toast && (
        <div className={`inline-toast ${toast.isError ? 'error' : ''}`} role="status">
          {toast.text}
        </div>
      )}
    </div>
  );
}
