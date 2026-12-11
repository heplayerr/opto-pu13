export type UserRole = 'engineer' | 'supervisor';

export interface PanelFieldConfig {
  id: string;
  label: string;
  field_type: string;
  font_scale?: string;
  format_regex?: string;
  dictionary?: string;
  required?: boolean;
  tolerance?: number | null;
  label_expected?: string;
  label_quad?: number[][];
  quad: number[][];
}

export interface PanelConfig {
  id: string;
  name: string;
  panel_model: string;
  version: string;
  canonical_width: number;
  canonical_height: number;
  min_confidence: number;
  fields: PanelFieldConfig[];
  panel_buttons?: Array<{ id: string; label: string; rel_to_display: number[] }>;
}

export interface CycleProgramStep {
  step_id: number;
  name: string;
  command: string | null;
  expected_state: string;
  expected_mnsto_mode?: string;
  expected_warnings?: string;
  timeout_sec: number;
  expected_fields: Record<string, Record<string, unknown>>;
}

export interface CycleProgram {
  id: string;
  name: string;
  description: string;
  panel_config_id: string;
  gyro_max_duration_sec: number;
  steps: CycleProgramStep[];
}

export interface FieldReading {
  field_id: string;
  label: string;
  value: string;
  confidence: number;
  needs_review: boolean;
  is_empty: boolean;
  partially_dimmed: boolean;
  label_present: boolean;
  format_valid: boolean;
}

export interface FrameAnalysis {
  frame_idx: number;
  timestamp_ms: number;
  detected: boolean;
  detection_confidence: number;
  detection_reason: string;
  angle_deg: number;
  quad: number[][] | null;
  buttons: Record<string, { label: string; state: string; confidence: number }>;
  timings_ms: {
    detect_ms: number;
    preprocess_ms: number;
    recognize_ms: number;
    total_ms: number;
  };
  fields: Record<string, FieldReading>;
}

export interface CycleStepResult {
  step_id: number;
  step_name: string;
  command_sent: string | null;
  started_ms: number;
  finished_ms: number;
  duration_ms: number;
  verdict: string;
  verdict_details: string;
  expected: Record<string, Record<string, unknown>>;
  actual: Record<string, string>;
  deviations: Record<string, Record<string, unknown>>;
  confidences: Record<string, number>;
  evidence_frame_path: string | null;
  evidence_overlay_path: string | null;
  frame_idx: number;
  needs_review: boolean;
}

export interface AnomalyItem {
  id?: number;
  frame_idx: number;
  timestamp_ms: number;
  field_id: string;
  anomaly_type: string;
  severity: 'critical' | 'warning' | string;
  description: string;
  evidence_frame_path: string | null;
}

export interface EventLogItem {
  id?: number;
  timestamp_ms: number;
  frame_idx: number | null;
  level: string;
  field_id: string | null;
  message: string;
}

export interface CycleSummary {
  cycle_code: string;
  program_id: string;
  program_name: string;
  panel_config_id: string;
  source_type: string;
  source_target: string;
  operator_id: string;
  shift_name: string;
  algorithm_version: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  overall_verdict: string;
  gyro_started_ms: number | null;
  gyro_finished_ms: number | null;
  gyro_status: string;
  frames_processed: number;
  avg_frame_ms: number;
  avg_confidence: number;
  closed_automatically: boolean;
  azimuth_deg: number | null;
  anomalies_count?: number;
  steps_count?: number;
}

export interface CycleDetail extends CycleSummary {
  summary: {
    detected_frames?: number;
    detection_rate?: number;
    anomalies_count?: number;
  };
  steps: CycleStepResult[];
  anomalies: AnomalyItem[];
  events: EventLogItem[];
}

export interface SourceOption {
  name: string;
  path: string;
  type: 'video' | 'png_sequence' | 'stream';
}

export interface SamplesResponse {
  videos: SourceOption[];
  png_sequences: SourceOption[];
  streams: SourceOption[];
  batch_sample_files: string[];
}

export interface BatchJob {
  batch_id: string;
  created_at: string;
  program_id: string;
  total_files: number;
  completed_files: number;
  failed_files: number;
  status: string;
  items: Array<{
    filename: string;
    status: string;
    cycle_code: string | null;
    overall_verdict: string | null;
    error_message: string | null;
  }>;
}

export interface AnalyticsData {
  kpis: {
    total_cycles: number;
    passed_cycles: number;
    failed_cycles: number;
    auto_closed_pct: number;
    avg_frame_ms: number;
    avg_confidence_pct: number;
    total_anomalies: number;
  };
  fields_metrics: Array<{
    field_id: string;
    precision_pct: number;
    recall_pct: number;
    mismatches: number;
    samples: number;
  }>;
  step_durations: Array<{
    step: string;
    avg_ms: number;
    max_ms: number;
    count: number;
  }>;
  azimuth_repeatability: {
    mean_deg: number;
    std_deg: number;
    spread_deg: number;
    series: Array<{ cycle_code: string; azimuth_deg: number; started_at: string }>;
  };
  shifts: Array<{
    shift: string;
    total: number;
    passed: number;
    mismatches: number;
    anomalies: number;
  }>;
  anomalies_by_type: Array<{ type: string; count: number }>;
}
