import { FolderPlus, Trash2, X } from 'lucide-react';
import type { ProjectSummary } from '../types';

interface ProjectsDrawerProps {
  open: boolean;
  projects: ProjectSummary[];
  activeProjectId: string | null;
  onSelect: (id: string) => void;
  onCreateNew: () => void;
  onDelete: (id: string) => void;
  onClose: () => void;
}

export function ProjectsDrawer({
  open,
  projects,
  activeProjectId,
  onSelect,
  onCreateNew,
  onDelete,
  onClose,
}: ProjectsDrawerProps) {
  if (!open) return null;

  return (
    <div className="overlay drawer-mode" onClick={onClose} role="dialog" aria-modal="true" aria-label="Saved Projects">
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h2>Studio Projects</h2>
          <button className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close projects drawer">
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          <button id="drawer-new-project-btn" className="btn btn-primary" onClick={onCreateNew}>
            <FolderPlus size={14} />
            New Project
          </button>

          <div className="section-label" style={{ marginTop: 6 }}>
            Saved ({projects.length})
          </div>

          {projects.map((p) => (
            <div
              key={p.id}
              className={`project-list-item ${p.id === activeProjectId ? 'active' : ''}`}
              onClick={() => onSelect(p.id)}
            >
              <div className="project-item-meta">
                <span className="project-item-title">{p.title}</span>
                <span className="project-item-sub">
                  {p.context.replace('_', '/')} · {p.segment_count} cues
                  {p.latest_duration_sec > 0 ? ` · ${p.latest_duration_sec.toFixed(1)}s` : ''}
                </span>
              </div>
              {projects.length > 1 && (
                <button
                  className="btn btn-danger-ghost btn-icon"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDelete(p.id);
                  }}
                  aria-label={`Delete ${p.title}`}
                >
                  <Trash2 size={13} />
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
