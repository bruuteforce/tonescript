import { useCallback, useEffect, useState } from 'react';
import { Check, Copy, Download, Loader2, Trash2, X } from 'lucide-react';
import { api } from '../api';
import type { EnginesPayload, KokoroStatus } from '../types';

interface DiagnosticsModalProps {
  open: boolean;
  engines: EnginesPayload | null;
  onClose: () => void;
  onEnginesChanged?: () => Promise<void> | void;
}

function formatMb(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function DiagnosticsModal({
  open,
  engines,
  onClose,
  onEnginesChanged,
}: DiagnosticsModalProps) {
  const [copied, setCopied] = useState(false);
  const [kokoro, setKokoro] = useState<KokoroStatus | null>(null);
  const [selectedVariant, setSelectedVariant] = useState<'int8' | 'fp16' | 'fp32'>('int8');
  const [actionBusy, setActionBusy] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const loadKokoro = useCallback(async () => {
    try {
      const status = await api.getKokoroStatus();
      setKokoro(status);
      if (status.installed_variant) {
        setSelectedVariant(status.installed_variant);
      }
      return status;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    setLocalError(null);
    void loadKokoro();
  }, [open, loadKokoro]);

  // Poll live progress while downloading or verifying
  useEffect(() => {
    if (!open || !kokoro) return;
    if (kokoro.state !== 'downloading' && kokoro.state !== 'verifying') return;

    const timer = window.setInterval(async () => {
      const next = await loadKokoro();
      if (next && next.state !== 'downloading' && next.state !== 'verifying') {
        if (next.state === 'ready' && onEnginesChanged) {
          await onEnginesChanged();
        }
      }
    }, 650);
    return () => window.clearInterval(timer);
  }, [open, kokoro, loadKokoro, onEnginesChanged]);

  if (!open) return null;

  const isDownloading = kokoro?.state === 'downloading' || kokoro?.state === 'verifying';
  const alreadyHasSelected =
    kokoro?.state === 'ready' && kokoro?.installed_variant === selectedVariant;

  const handleDownload = async () => {
    setLocalError(null);
    setActionBusy(true);
    try {
      const next = await api.startKokoroDownload(selectedVariant);
      setKokoro(next);
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : 'Failed to start download.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleRemove = async () => {
    setLocalError(null);
    setActionBusy(true);
    try {
      const next = await api.removeKokoroModels();
      setKokoro(next);
      if (onEnginesChanged) await onEnginesChanged();
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : 'Failed to remove model files.');
    } finally {
      setActionBusy(false);
    }
  };

  const copyDiagnostics = async () => {
    if (!engines) return;
    await navigator.clipboard.writeText(
      JSON.stringify({ engines, kokoro }, null, 2),
    );
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div
      className="overlay"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Engines and Diagnostics"
    >
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h2>Engines &amp; System Diagnostics</h2>
          <button
            className="btn btn-ghost btn-icon"
            onClick={onClose}
            aria-label="Close diagnostics"
          >
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          {engines ? (
            <>
              <div className="section-label">Pluggable Audio Engines</div>
              {engines.engines.map((eng) => (
                <div className="diag-row" key={eng.id}>
                  <div className="diag-row-top">
                    <span className="diag-name">
                      {eng.name}{' '}
                      <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>
                        ({eng.license})
                      </span>
                    </span>
                    <span className={`diag-badge ${eng.active ? 'active' : ''}`}>
                      {eng.active ? 'Active' : eng.available ? 'Ready' : 'Optional'}
                    </span>
                  </div>
                  <div className="diag-note">{eng.notes}</div>
                </div>
              ))}

              {/* In-App Kokoro-82M Neural Voice Pack Downloader */}
              {kokoro && (
                <div className="kokoro-panel">
                  <div className="diag-row-top">
                    <span className="diag-name">Kokoro-82M Neural Voice Pack</span>
                    <span className={`diag-badge ${kokoro.state === 'ready' ? 'active' : ''}`}>
                      {kokoro.state === 'ready'
                        ? `Installed · ${kokoro.disk_mb} MB`
                        : isDownloading
                          ? `${kokoro.progress}%`
                          : 'Not Installed'}
                    </span>
                  </div>

                  <p className="diag-note" style={{ margin: 0 }}>
                    Apache 2.0 neural speech (54 voices incl. English &amp; Hindi). Downloads once
                    and runs 100% offline on CPU.
                  </p>

                  {!kokoro.package_installed && (
                    <div className="kokoro-warn">
                      Python package <code>kokoro-onnx</code> is not installed in this environment.
                      Run <code>pip install -r backend/requirements-kokoro.txt</code> (included
                      automatically in Docker images).
                    </div>
                  )}

                  <div className="variant-grid" role="radiogroup" aria-label="Kokoro model variant">
                    {kokoro.variants.map((v) => {
                      const active = selectedVariant === v.id;
                      const isCurrent = kokoro.installed_variant === v.id;
                      return (
                        <button
                          key={v.id}
                          type="button"
                          className={`variant-card ${active ? 'active' : ''}`}
                          onClick={() => setSelectedVariant(v.id)}
                          disabled={isDownloading}
                          aria-pressed={active}
                        >
                          <div className="variant-card-top">
                            <span className="variant-label">{v.label}</span>
                            <span className="variant-size">~{v.total_mb} MB</span>
                          </div>
                          <span className="variant-desc">{v.recommended_for}</span>
                          {isCurrent && <span className="variant-installed-tag">Installed</span>}
                        </button>
                      );
                    })}
                  </div>

                  {isDownloading && (
                    <div className="kokoro-progress-wrap">
                      <div className="kokoro-progress-meta">
                        <span>{kokoro.current_file || 'Downloading…'}</span>
                        <span>
                          {formatMb(kokoro.downloaded_bytes)} / {formatMb(kokoro.total_bytes)}
                        </span>
                      </div>
                      <div className="progress-track">
                        <div
                          className="progress-fill"
                          style={{ width: `${Math.max(4, kokoro.progress)}%` }}
                        />
                      </div>
                    </div>
                  )}

                  {(localError || kokoro.error_message) && (
                    <div className="kokoro-error">{localError || kokoro.error_message}</div>
                  )}

                  <div className="kokoro-actions">
                    <button
                      id="kokoro-download-btn"
                      className="btn btn-primary btn-sm"
                      onClick={handleDownload}
                      disabled={isDownloading || actionBusy || alreadyHasSelected}
                    >
                      {isDownloading || actionBusy ? (
                        <Loader2 size={13} className="spin" />
                      ) : (
                        <Download size={13} />
                      )}
                      {alreadyHasSelected
                        ? `${kokoro.installed_label} Ready`
                        : isDownloading
                          ? 'Downloading…'
                          : kokoro.installed_variant
                            ? `Switch to ${selectedVariant.toUpperCase()}`
                            : `Download ${selectedVariant.toUpperCase()} Pack`}
                    </button>

                    {kokoro.installed_variant && (
                      <button
                        id="kokoro-remove-btn"
                        className="btn btn-danger-ghost btn-sm"
                        onClick={handleRemove}
                        disabled={isDownloading || actionBusy}
                      >
                        <Trash2 size={13} />
                        Remove Weights
                      </button>
                    )}
                  </div>
                </div>
              )}

              <div className="section-label" style={{ marginTop: 6 }}>
                Runtime &amp; Cloud-Readiness
              </div>
              <div className="diag-kv-grid">
                <div className="diag-kv">
                  <div className="diag-kv-label">FFmpeg Mixer</div>
                  <div className="diag-kv-val">
                    {engines.ffmpeg_available ? 'Installed' : 'Missing'}
                  </div>
                </div>
                <div className="diag-kv">
                  <div className="diag-kv-label">Platform</div>
                  <div className="diag-kv-val">{engines.platform}</div>
                </div>
                <div className="diag-kv">
                  <div className="diag-kv-label">Auth Mode</div>
                  <div className="diag-kv-val">{engines.auth_mode}</div>
                </div>
                <div className="diag-kv">
                  <div className="diag-kv-label">Storage / DB</div>
                  <div className="diag-kv-val">
                    {engines.storage_backend} / {engines.database_type}
                  </div>
                </div>
              </div>
            </>
          ) : (
            <p className="diag-note">Loading diagnostics…</p>
          )}
        </div>

        <div className="modal-footer">
          <button
            className="btn btn-secondary"
            onClick={copyDiagnostics}
            disabled={!engines}
          >
            {copied ? <Check size={14} /> : <Copy size={14} />}
            {copied ? 'Copied JSON' : 'Copy Diagnostics'}
          </button>
          <button className="btn btn-primary" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
