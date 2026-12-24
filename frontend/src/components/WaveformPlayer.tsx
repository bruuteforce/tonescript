import { useEffect, useRef, useState } from 'react';
import { Download, Loader2, Pause, Play } from 'lucide-react';
import type { RenderJob } from '../types';

interface WaveformPlayerProps {
  job: RenderJob | null;
  projectTitle: string;
}

function formatTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return '00:00';
  const total = Math.floor(sec);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function WaveformPlayer({ job, projectTitle }: WaveformPlayerProps) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [peaks, setPeaks] = useState<number[]>([]);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);

  const audioUrl = job?.status === 'completed' ? job.audio_url : null;

  // Decode actual audio waveform peaks for visual scrubbing
  useEffect(() => {
    setIsPlaying(false);
    setCurrentTime(0);
    setDuration(job?.duration_sec ?? 0);
    if (!audioUrl) {
      setPeaks([]);
      return;
    }

    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(audioUrl);
        const buf = await res.arrayBuffer();
        const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        const ctx = new AudioCtx();
        const decoded = await ctx.decodeAudioData(buf);
        const raw = decoded.getChannelData(0);
        const bars = 96;
        const blockSize = Math.max(1, Math.floor(raw.length / bars));
        const nextPeaks: number[] = [];
        for (let i = 0; i < bars; i++) {
          let max = 0;
          const start = i * blockSize;
          for (let j = 0; j < blockSize && start + j < raw.length; j += 4) {
            const v = Math.abs(raw[start + j]);
            if (v > max) max = v;
          }
          nextPeaks.push(Math.max(0.08, Math.min(1, max)));
        }
        if (!cancelled) {
          setPeaks(nextPeaks);
          setDuration(decoded.duration);
        }
        await ctx.close();
      } catch {
        if (!cancelled) {
          // Graceful fallback decorative peaks
          setPeaks(Array.from({ length: 72 }, (_, i) => 0.18 + Math.abs(Math.sin(i * 0.42)) * 0.58));
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [audioUrl, job?.id, job?.duration_sec]);

  // Draw waveform canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, Math.floor(rect.width * dpr));
    canvas.height = Math.max(1, Math.floor(rect.height * dpr));
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, rect.width, rect.height);

    const bars = peaks.length || 72;
    const barGap = 2;
    const barWidth = Math.max(2, (rect.width - barGap * (bars - 1)) / bars);
    const progress = duration > 0 ? Math.min(1, currentTime / duration) : 0;
    const midY = rect.height / 2;

    for (let i = 0; i < bars; i++) {
      const amp = peaks.length ? peaks[i] : 0.14;
      const h = Math.max(3, amp * (rect.height - 8));
      const x = i * (barWidth + barGap);
      const played = i / bars <= progress;
      ctx.fillStyle = audioUrl
        ? played
          ? '#e09145'
          : 'rgba(242, 240, 235, 0.22)'
        : 'rgba(255, 255, 255, 0.08)';
      ctx.beginPath();
      ctx.roundRect(x, midY - h / 2, barWidth, h, 2);
      ctx.fill();
    }
  }, [peaks, currentTime, duration, audioUrl]);

  const togglePlay = async () => {
    const el = audioRef.current;
    if (!el || !audioUrl) return;
    if (el.paused) {
      await el.play();
      setIsPlaying(true);
    } else {
      el.pause();
      setIsPlaying(false);
    }
  };

  const handleSeek = (e: React.MouseEvent<HTMLDivElement>) => {
    const el = audioRef.current;
    if (!el || !audioUrl || duration <= 0) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    el.currentTime = ratio * duration;
    setCurrentTime(el.currentTime);
  };

  const isRendering = job?.status === 'queued' || job?.status === 'running';
  const fileSlug = (projectTitle || 'tonescript-mix')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');

  return (
    <footer className="transport-bar" aria-label="Audio playback and export">
      {audioUrl && (
        <audio
          ref={audioRef}
          src={audioUrl}
          preload="metadata"
          onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
          onLoadedMetadata={(e) => {
            if (Number.isFinite(e.currentTarget.duration)) {
              setDuration(e.currentTarget.duration);
            }
          }}
          onEnded={() => setIsPlaying(false)}
          onPause={() => setIsPlaying(false)}
          onPlay={() => setIsPlaying(true)}
        />
      )}

      <button
        id="transport-play-btn"
        className="transport-play-btn"
        onClick={togglePlay}
        disabled={!audioUrl}
        aria-label={isPlaying ? 'Pause master mix' : 'Play master mix'}
      >
        {isRendering ? (
          <Loader2 size={18} className="spin" />
        ) : isPlaying ? (
          <Pause size={18} fill="currentColor" />
        ) : (
          <Play size={18} fill="currentColor" style={{ marginLeft: 2 }} />
        )}
      </button>

      <div className="transport-center">
        <div className="transport-meta">
          <span className="transport-status">
            {isRendering
              ? `${job?.current_step} (${job?.progress ?? 0}%)`
              : job?.status === 'failed'
                ? `Render failed: ${job.error_message || 'Unknown error'}`
                : audioUrl
                  ? `${job?.engine_used || 'Audio ready'} · ${job?.output_format.toUpperCase()} · ${Math.max(1, Math.round((job?.file_size_bytes || 0) / 1024))} KB`
                  : 'Render your cue sheet to preview and export mastered audio.'}
          </span>
          <span className="transport-time">
            {audioUrl ? `${formatTime(currentTime)} / ${formatTime(duration)}` : '--:-- / --:--'}
          </span>
        </div>

        {isRendering ? (
          <div className="progress-track" role="progressbar" aria-valuenow={job?.progress ?? 0} aria-valuemin={0} aria-valuemax={100}>
            <div className="progress-fill" style={{ width: `${Math.max(6, job?.progress ?? 6)}%` }} />
          </div>
        ) : (
          <div className="waveform-canvas-wrap" onClick={handleSeek} title={audioUrl ? 'Click to seek' : undefined}>
            <canvas ref={canvasRef} className="waveform-canvas" />
          </div>
        )}
      </div>

      <div className="transport-right">
        {audioUrl ? (
          <a
            id="download-master-btn"
            href={audioUrl}
            download={`${fileSlug || 'tonescript-mix'}.${job?.output_format || 'mp3'}`}
            className="btn btn-secondary"
          >
            <Download size={14} />
            Export {job?.output_format.toUpperCase()}
          </a>
        ) : (
          <button className="btn btn-secondary" disabled>
            <Download size={14} />
            Export
          </button>
        )}
      </div>
    </footer>
  );
}
