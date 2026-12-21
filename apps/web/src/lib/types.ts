export type ProductionMode = "auto" | "manual_clips";

export type JobStatus =
  | "queued"
  | "analyzing"
  | "script_generating"
  | "storyboard_generating"
  | "awaiting_review"
  | "awaiting_manual_assets"
  | "manual_assets_ready"
  | "assembling"
  | "asset_generating"
  | "audio_generating"
  | "rendering"
  | "quality_check"
  | "completed"
  | "failed"
  | "retry_scheduled"
  | "cancelled";

export type LogLevel = "debug" | "info" | "warning" | "error";

export type JobRow = {
  id: string;
  article_id: string;
  production_mode: ProductionMode;
  status: JobStatus;
  current_stage: string;
  progress: number;
  priority: number;
  retry_count: number;
  max_retries: number;
  last_error: string | null;
  lease_owner: string | null;
  lease_expires_at: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
};

export type LogRow = {
  id: string;
  job_id: string | null;
  stage: string;
  level: LogLevel;
  message: string;
  provider: string | null;
  created_at: string;
};
