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
  | "approved"
  | "completed"
  | "failed"
  | "retry_scheduled"
  | "cancelled";

export type LogLevel = "debug" | "info" | "warning" | "error";

export type SourceHealth = "unknown" | "healthy" | "degraded" | "error";

export type ArticleStatus =
  | "discovered"
  | "extracting"
  | "extracted"
  | "analyzing"
  | "eligible"
  | "rejected"
  | "queued"
  | "duplicate"
  | "extraction_failed"
  | "analysis_failed";

export type ExtractionStatus = "pending" | "extracting" | "extracted" | "failed";

export type IngestionTrigger = "scheduled" | "manual" | "historical";

export type IngestionRunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export type SourceRow = {
  id: string;
  name: string;
  feed_url: string;
  website_url: string | null;
  category: string | null;
  language: string;
  enabled: boolean;
  health_status: SourceHealth;
  last_synced_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  feed_title: string | null;
  feed_item_count: number | null;
  archive_checked_at: string | null;
  archive_oldest_at: string | null;
  sitemap_url: string | null;
  created_at: string;
};

export type ArticleRow = {
  id: string;
  source_id: string;
  title: string;
  canonical_url: string;
  published_at: string | null;
  wib_published_date: string | null;
  status: ArticleStatus;
  extraction_status: ExtractionStatus;
  extraction_method: string | null;
  extraction_error: string | null;
  near_duplicate_of: string | null;
  discovered_at: string;
  sourceName: string | null;
  openJobId: string | null;
};

export type IngestionRunRow = {
  id: string;
  source_id: string | null;
  trigger: IngestionTrigger;
  status: IngestionRunStatus;
  range_from: string | null;
  range_to: string | null;
  items_found: number;
  items_imported: number;
  items_skipped_video: number;
  items_skipped_duplicate: number;
  items_skipped_cap: number;
  items_failed: number;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  sourceName: string | null;
};

export type ScriptStatus = "draft" | "approved" | "rejected";

export type EligibilityStatus = "pending" | "eligible" | "rejected";

export type VisualType = "ai_image" | "motion_graphic" | "manual_clip";

export type JobDetail = JobRow & {
  articleTitle: string | null;
  articleUrl: string | null;
};

export type AnalysisRow = {
  id: string;
  article_id: string;
  model: string;
  prompt_version: string;
  topic: string | null;
  summary: string | null;
  main_facts: string[];
  entities: string[];
  dates_numbers: string[];
  story_angle: string | null;
  quality_score: number | null;
  eligibility_score: number | null;
  eligibility_status: EligibilityStatus;
  estimated_duration_seconds: number | null;
  rejection_reason: string | null;
  created_at: string;
};

export type ScriptRow = {
  id: string;
  article_id: string;
  job_id: string | null;
  version: number;
  status: ScriptStatus;
  language: string;
  tone: string;
  hook: string;
  context: string | null;
  main_story: string | null;
  supporting_facts: string[];
  closing: string | null;
  full_text: string;
  word_count: number | null;
  estimated_duration_seconds: number | null;
  model: string | null;
  prompt_version: string | null;
  approved_at: string | null;
  created_at: string;
};

export type SceneRow = {
  id: string;
  job_id: string;
  scene_order: number;
  duration_seconds: number | string;
  narration: string | null;
  subtitle_text: string | null;
  visual_type: VisualType;
  visual_prompt: string | null;
  negative_prompt: string | null;
  motion_preset: string | null;
  transition: string | null;
  asset_requirements: string | null;
  prompt_pack: Record<string, unknown> | null;
  generation_status: string;
};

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
