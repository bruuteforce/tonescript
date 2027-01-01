import type {
  ASRStatus,
  ContextId,
  EnginesPayload,
  KokoroStatus,
  PresetsPayload,
  ProjectDetail,
  ProjectSettings,
  ProjectSummary,
  RenderJob,
  SegmentItem,
  TranscriptionResult,
} from './types';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) message = String(body.detail);
    } catch {
      // Keep status fallback
    }
    throw new Error(message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  getPresets: () => request<PresetsPayload>('/api/presets'),
  getEngines: () => request<EnginesPayload>('/api/engines'),
  listProjects: () => request<ProjectSummary[]>('/api/projects'),
  getProject: (id: string) => request<ProjectDetail>(`/api/projects/${id}`),
  createProject: (payload: {
    title: string;
    context: ContextId;
    source_text: string;
    settings?: Partial<ProjectSettings>;
  }) =>
    request<ProjectDetail>('/api/projects', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateProject: (
    id: string,
    payload: {
      title?: string;
      context?: ContextId;
      source_text?: string;
      settings?: Partial<ProjectSettings>;
    },
  ) =>
    request<ProjectDetail>(`/api/projects/${id}/update`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteProject: (id: string) =>
    request<void>(`/api/projects/${id}`, { method: 'DELETE' }),
  uploadFile: (id: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<ProjectDetail>(`/api/projects/${id}/upload`, {
      method: 'POST',
      body: form,
    });
  },
  parseScript: (
    id: string,
    payload: {
      source_text: string;
      context: ContextId;
      settings: Partial<ProjectSettings>;
    },
  ) =>
    request<ProjectDetail>(`/api/projects/${id}/parse`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  saveSegments: (id: string, segments: SegmentItem[]) =>
    request<SegmentItem[]>(`/api/projects/${id}/segments/save`, {
      method: 'POST',
      body: JSON.stringify({ segments }),
    }),
  previewSegmentUrl: (projectId: string, segmentId: string) =>
    `/api/projects/${projectId}/segments/${segmentId}/preview`,
  startRender: (projectId: string, outputFormat: string) =>
    request<RenderJob>(`/api/projects/${projectId}/render`, {
      method: 'POST',
      body: JSON.stringify({ output_format: outputFormat }),
    }),
  getJob: (jobId: string) => request<RenderJob>(`/api/jobs/${jobId}`),
  getKokoroStatus: () => request<KokoroStatus>('/api/models/kokoro/status'),
  startKokoroDownload: (variant: 'int8' | 'fp16' | 'fp32') =>
    request<KokoroStatus>('/api/models/kokoro/download', {
      method: 'POST',
      body: JSON.stringify({ variant }),
    }),
  removeKokoroModels: () =>
    request<KokoroStatus>('/api/models/kokoro/remove', {
      method: 'POST',
    }),
  getASRStatus: () => request<ASRStatus>('/api/asr/status'),
  transcribeAudio: (file: File | Blob, filename: string, language: string, keywords: string) => {
    const form = new FormData();
    form.append('file', file, filename);
    form.append('language', language);
    form.append('keywords', keywords);
    return request<TranscriptionResult>('/api/asr/transcribe', {
      method: 'POST',
      body: form,
    });
  },
  clearTinyASRCache: () =>
    request<{ status: string; disk_mb: number; cached_files: string[] }>('/api/models/tinyasr/remove', {
      method: 'POST',
    }),
};
