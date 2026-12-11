import type {
  AnalyticsData,
  BatchJob,
  CycleDetail,
  CycleProgram,
  CycleSummary,
  FrameAnalysis,
  PanelConfig,
  SamplesResponse,
} from './types';

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => jsonFetch<{ status: string; algorithm_version: string; cpu_percent: number; memory_percent: number }>('/api/health'),
  samples: () => jsonFetch<SamplesResponse>('/api/sources/samples'),
  panels: () => jsonFetch<PanelConfig[]>('/api/panels'),
  savePanel: (panel: PanelConfig) =>
    jsonFetch<PanelConfig>(`/api/panels/${encodeURIComponent(panel.id)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(panel),
    }),
  createPanel: (panel: PanelConfig) =>
    jsonFetch<PanelConfig>('/api/panels', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(panel),
    }),
  duplicatePanel: (sourceId: string, newId: string, newName?: string) =>
    jsonFetch<PanelConfig>(`/api/panels/${encodeURIComponent(sourceId)}/duplicate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ new_id: newId, new_name: newName }),
    }),
  programs: () => jsonFetch<CycleProgram[]>('/api/cycles/programs'),
  preview: (payload: {
    source_type: string;
    source_target: string;
    panel_config_id: string;
    panel_config_override?: PanelConfig;
    frame_index?: number;
  }) =>
    jsonFetch<{ analysis: FrameAnalysis; warped_image: string; overlay_image: string; raw_image: string }>('/api/cv/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  runCycle: (payload: {
    source_type: string;
    source_target: string;
    program_id: string;
    panel_config_id: string;
    operator_id: string;
    shift_name: string;
    start_step_id?: number;
    frame_step?: number;
    existing_cycle_code?: string;
    rerun_step_id?: number;
  }) =>
    jsonFetch<CycleDetail>('/api/cycles/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  cycles: () => jsonFetch<CycleSummary[]>('/api/cycles'),
  cycleDetail: (code: string) => jsonFetch<CycleDetail>(`/api/cycles/${encodeURIComponent(code)}`),
  uploadSource: async (files: FileList | File[]) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append('files', f));
    return jsonFetch<{ source_type: 'video' | 'png_sequence'; source_target: string; name: string }>('/api/sources/upload', {
      method: 'POST',
      body: fd,
    });
  },
  runBatchSamples: (payload: { program_id: string; panel_config_id: string; operator_id: string; shift_name: string }) =>
    jsonFetch<BatchJob>('/api/batch/run-samples', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  uploadBatch: async (files: FileList | File[], programId: string, panelConfigId: string, operatorId: string, shiftName: string) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append('files', f));
    fd.append('program_id', programId);
    fd.append('panel_config_id', panelConfigId);
    fd.append('operator_id', operatorId);
    fd.append('shift_name', shiftName);
    return jsonFetch<BatchJob>('/api/batch/upload', { method: 'POST', body: fd });
  },
  batches: () => jsonFetch<BatchJob[]>('/api/batch'),
  analytics: () => jsonFetch<AnalyticsData>('/api/analytics'),
};

export function wsLiveUrl(): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/ws/live`;
}
