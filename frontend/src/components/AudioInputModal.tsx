import { useEffect, useRef, useState } from 'react';
import {
  Check,
  Copy,
  FileAudio,
  Loader2,
  Mic,
  Square,
  Upload,
  Wand2,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { ASRStatus, TranscriptionResult } from '../types';

interface AudioInputModalProps {
  open: boolean;
  onClose: () => void;
  onApplyText: (text: string, mode: 'replace' | 'append', analyzeImmediately: boolean) => Promise<void> | void;
  onEngineUpdated?: () => Promise<void> | void;
}

function formatTimer(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function AudioInputModal({
  open,
  onClose,
  onApplyText,
  onEngineUpdated,
}: AudioInputModalProps) {
  const [tab, setTab] = useState<'mic' | 'file'>('mic');
  const [asrStatus, setAsrStatus] = useState<ASRStatus | null>(null);
  const [language, setLanguage] = useState('en');
  const [keywords, setKeywords] = useState('');
  const [insertMode, setInsertMode] = useState<'replace' | 'append'>('append');

  const [recording, setRecording] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [micLevel, setMicLevel] = useState(0);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [transcribing, setTranscribing] = useState(false);
  const [result, setResult] = useState<TranscriptionResult | null>(null);
  const [editedText, setEditedText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [copiedFmt, setCopiedFmt] = useState<'srt' | 'vtt' | null>(null);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);
  const timerRef = useRef<number | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const isSecureForMic =
    typeof window !== 'undefined' &&
    (window.isSecureContext ||
      window.location.hostname === 'localhost' ||
      window.location.hostname === '127.0.0.1');

  const stopMicHardware = () => {
    if (timerRef.current) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (rafRef.current) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) track.stop();
      streamRef.current = null;
    }
    setMicLevel(0);
    setRecording(false);
  };

  useEffect(() => {
    if (!open) {
      stopMicHardware();
      return;
    }
    setError(null);
    if (!isSecureForMic) setTab('file');
    void (async () => {
      try {
        const st = await api.getASRStatus();
        setAsrStatus(st);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not check speech-to-text engine.');
      }
    })();
    return () => {
      stopMicHardware();
    };
  }, [open, isSecureForMic]);

  if (!open) return null;

  const runTranscribe = async (blobOrFile: File | Blob, filename: string) => {
    setError(null);
    setTranscribing(true);
    try {
      const res = await api.transcribeAudio(blobOrFile, filename, language, keywords);
      setResult(res);
      setEditedText(res.text);
      if (!res.text.trim()) {
        setError('No speech was detected in that clip. Try speaking closer to the mic or picking a specific language.');
      }
      if (onEngineUpdated) await onEngineUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Transcription failed.');
    } finally {
      setTranscribing(false);
    }
  };

  const startRecording = async () => {
    setError(null);
    setResult(null);
    setEditedText('');
    setRecordSeconds(0);
    chunksRef.current = [];

    if (!navigator.mediaDevices?.getUserMedia) {
      setError('Live microphone capture is unavailable in this browser. Switch to Import Audio File instead.');
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;

      const mimeCandidates = [
        'audio/webm;codecs=opus',
        'audio/webm',
        'audio/ogg;codecs=opus',
        'audio/mp4',
      ];
      const supportedMime = mimeCandidates.find(
        (m) => typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported(m),
      );
      const recorder = supportedMime
        ? new MediaRecorder(stream, { mimeType: supportedMime })
        : new MediaRecorder(stream);

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = () => {
        const mime = recorder.mimeType || 'audio/webm';
        const ext = mime.includes('mp4') ? 'm4a' : mime.includes('ogg') ? 'ogg' : 'webm';
        const blob = new Blob(chunksRef.current, { type: mime });
        stopMicHardware();
        if (blob.size > 200) {
          void runTranscribe(blob, `dictation.${ext}`);
        }
      };

      // Live Web Audio input level meter
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      const tickLevel = () => {
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) {
          const norm = (data[i] - 128) / 128;
          sum += norm * norm;
        }
        setMicLevel(Math.min(1, Math.sqrt(sum / data.length) * 3.2));
        rafRef.current = requestAnimationFrame(tickLevel);
      };
      tickLevel();

      mediaRecorderRef.current = recorder;
      recorder.start(250);
      setRecording(true);
      timerRef.current = window.setInterval(() => {
        setRecordSeconds((s) => s + 1);
      }, 1000);
    } catch (err) {
      stopMicHardware();
      setError(
        err instanceof Error
          ? `Microphone access failed: ${err.message}`
          : 'Could not access microphone.',
      );
    }
  };

  const stopRecording = () => {
    const rec = mediaRecorderRef.current;
    if (rec && rec.state !== 'inactive') {
      rec.stop();
    } else {
      stopMicHardware();
    }
  };

  const copySubs = async (fmt: 'srt' | 'vtt') => {
    if (!result) return;
    const text = fmt === 'srt' ? result.srt : result.vtt;
    if (!text) return;
    await navigator.clipboard.writeText(text);
    setCopiedFmt(fmt);
    window.setTimeout(() => setCopiedFmt(null), 1800);
  };

  const handleApply = async (analyzeNow: boolean) => {
    if (!editedText.trim()) return;
    await onApplyText(editedText.trim(), insertMode, analyzeNow);
    onClose();
  };

  return (
    <div
      className="overlay"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Dictate or Import Audio"
    >
      <div className="modal asr-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h2>Dictate &amp; Audio to Script</h2>
          <button
            className="btn btn-ghost btn-icon"
            onClick={onClose}
            aria-label="Close dictate modal"
          >
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          <div className="asr-sub-note">
            <span>
              Powered by <strong>{asrStatus?.engine_name ?? 'TinyASR (Local CPU)'}</strong> ·
              offline after first ~32 MB language pack download
              {asrStatus && asrStatus.disk_mb > 0 ? ` (${asrStatus.disk_mb} MB cached)` : ''}.
            </span>
          </div>

          {asrStatus && !asrStatus.available && (
            <div className="kokoro-warn">
              Speech-to-text runtime is not installed. Run{' '}
              <code>pip install -r backend/requirements-tinyasr.txt</code> (pre-installed in Docker
              images).
            </div>
          )}

          <div className="asr-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'mic'}
              className={`asr-tab ${tab === 'mic' ? 'active' : ''}`}
              onClick={() => setTab('mic')}
              disabled={recording || transcribing}
            >
              <Mic size={14} />
              Record Mic
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'file'}
              className={`asr-tab ${tab === 'file' ? 'active' : ''}`}
              onClick={() => setTab('file')}
              disabled={recording || transcribing}
            >
              <FileAudio size={14} />
              Import Audio File
            </button>
          </div>

          <div className="control-grid">
            <div className="field">
              <label htmlFor="asr-language">Spoken Language</label>
              <select
                id="asr-language"
                className="select-input"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                disabled={recording || transcribing}
              >
                {(asrStatus?.languages ?? [{ code: 'en', name: 'English' }]).map((lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.name} ({lang.code})
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="asr-keywords">Keywords (optional)</label>
              <input
                id="asr-keywords"
                className="text-input"
                value={keywords}
                onChange={(e) => setKeywords(e.target.value)}
                placeholder="e.g. ToneScript, Aria, Marcus"
                disabled={recording || transcribing}
              />
            </div>
          </div>

          {tab === 'mic' ? (
            <div className="asr-recorder-box">
              {!isSecureForMic && (
                <div className="kokoro-warn" style={{ width: '100%' }}>
                  Browsers block live microphone access on plain <code>http://</code> LAN addresses.
                  Use <strong>Import Audio File</strong> on this device, or open ToneScript via{' '}
                  <code>localhost</code> / Tailscale HTTPS.
                </div>
              )}

              <button
                id="asr-record-btn"
                type="button"
                className={`asr-mic-btn ${recording ? 'recording' : ''}`}
                onClick={recording ? stopRecording : startRecording}
                disabled={transcribing || asrStatus?.available === false}
                aria-label={recording ? 'Stop recording and transcribe' : 'Start microphone recording'}
              >
                {transcribing ? (
                  <Loader2 size={24} className="spin" />
                ) : recording ? (
                  <Square size={20} fill="currentColor" />
                ) : (
                  <Mic size={24} />
                )}
              </button>

              <div className="asr-rec-status">
                {transcribing
                  ? 'Transcribing offline with TinyASR…'
                  : recording
                    ? `Recording · ${formatTimer(recordSeconds)} (click stop to transcribe)`
                    : 'Click to start dictating your script'}
              </div>

              <div className="asr-meter-track" aria-hidden="true">
                <div
                  className="asr-meter-fill"
                  style={{ width: `${recording ? Math.max(4, Math.round(micLevel * 100)) : 0}%` }}
                />
              </div>
            </div>
          ) : (
            <div className="asr-file-box">
              <input
                ref={fileRef}
                type="file"
                accept="audio/*,.wav,.mp3,.m4a,.ogg,.webm,.flac,.aac"
                className="hidden-input"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) {
                    setSelectedFile(f);
                    setError(null);
                  }
                  e.target.value = '';
                }}
              />
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => fileRef.current?.click()}
                disabled={transcribing}
              >
                <Upload size={14} />
                {selectedFile ? `Selected: ${selectedFile.name}` : 'Choose Audio File (WAV/MP3/M4A/OGG)'}
              </button>
              <button
                id="asr-transcribe-file-btn"
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  if (selectedFile) void runTranscribe(selectedFile, selectedFile.name);
                }}
                disabled={!selectedFile || transcribing || asrStatus?.available === false}
              >
                {transcribing ? <Loader2 size={14} className="spin" /> : <FileAudio size={14} />}
                {transcribing ? 'Transcribing…' : 'Transcribe Audio'}
              </button>
            </div>
          )}

          {error && <div className="kokoro-error">{error}</div>}

          {result && (
            <div className="asr-result-box">
              <div className="diag-row-top">
                <span className="diag-name">
                  Transcript ({result.language || language} · {result.duration_sec.toFixed(1)}s)
                </span>
                <div style={{ display: 'flex', gap: 6 }}>
                  {result.srt && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => copySubs('srt')}
                    >
                      {copiedFmt === 'srt' ? <Check size={12} /> : <Copy size={12} />}
                      {copiedFmt === 'srt' ? 'Copied SRT' : 'SRT'}
                    </button>
                  )}
                  {result.vtt && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => copySubs('vtt')}
                    >
                      {copiedFmt === 'vtt' ? <Check size={12} /> : <Copy size={12} />}
                      {copiedFmt === 'vtt' ? 'Copied VTT' : 'VTT'}
                    </button>
                  )}
                </div>
              </div>

              <textarea
                id="asr-transcript-text"
                className="cue-text-input"
                rows={4}
                value={editedText}
                onChange={(e) => setEditedText(e.target.value)}
                aria-label="Editable transcript"
              />

              <div className="asr-insert-row">
                <div className="format-pills" style={{ maxWidth: 210 }}>
                  <button
                    type="button"
                    className={`format-pill ${insertMode === 'append' ? 'active' : ''}`}
                    onClick={() => setInsertMode('append')}
                  >
                    Append
                  </button>
                  <button
                    type="button"
                    className={`format-pill ${insertMode === 'replace' ? 'active' : ''}`}
                    onClick={() => setInsertMode('replace')}
                  >
                    Replace
                  </button>
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => void handleApply(false)}
                    disabled={!editedText.trim()}
                  >
                    Insert into Script
                  </button>
                  <button
                    id="asr-apply-analyze-btn"
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => void handleApply(true)}
                    disabled={!editedText.trim()}
                  >
                    <Wand2 size={13} />
                    Insert &amp; Analyze Cues
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
