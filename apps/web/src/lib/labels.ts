import type { JobStatus, LogLevel, ProductionMode } from "./types";

export type Tone = "neutral" | "active" | "attention" | "danger" | "done";

export type AttentionStatus =
  | "failed"
  | "awaiting_review"
  | "awaiting_manual_assets"
  | "retry_scheduled";

export type QueueFilter = "semua" | "berjalan" | "perhatian" | "selesai";

export const JOB_STATUS_META: Record<JobStatus, { label: string; tone: Tone }> = {
  queued: { label: "Menunggu antrean", tone: "neutral" },
  analyzing: { label: "Menganalisis artikel", tone: "active" },
  script_generating: { label: "Menyusun naskah", tone: "active" },
  storyboard_generating: { label: "Membuat storyboard", tone: "active" },
  awaiting_review: { label: "Menunggu review", tone: "attention" },
  awaiting_manual_assets: { label: "Menunggu klip manual", tone: "attention" },
  manual_assets_ready: { label: "Klip manual siap", tone: "active" },
  assembling: { label: "Merakit timeline", tone: "active" },
  asset_generating: { label: "Membuat aset visual", tone: "active" },
  audio_generating: { label: "Membuat suara", tone: "active" },
  rendering: { label: "Merender video", tone: "active" },
  quality_check: { label: "Pemeriksaan kualitas", tone: "active" },
  completed: { label: "Selesai", tone: "done" },
  failed: { label: "Gagal", tone: "danger" },
  retry_scheduled: { label: "Dijadwalkan ulang", tone: "attention" },
  cancelled: { label: "Dibatalkan", tone: "neutral" },
};

export const LOG_LEVEL_META: Record<LogLevel, { label: string; tone: Tone }> = {
  debug: { label: "Debug", tone: "neutral" },
  info: { label: "Info", tone: "active" },
  warning: { label: "Peringatan", tone: "attention" },
  error: { label: "Galat", tone: "danger" },
};

export const PRODUCTION_MODE_LABEL: Record<ProductionMode, string> = {
  auto: "Otomatis penuh",
  manual_clips: "Klip manual",
};

export const ATTENTION_STATUSES: readonly AttentionStatus[] = [
  "failed",
  "awaiting_review",
  "awaiting_manual_assets",
  "retry_scheduled",
];

export const ATTENTION_LABELS: Record<AttentionStatus, string> = {
  failed: "job gagal",
  awaiting_review: "job menunggu review",
  awaiting_manual_assets: "job menunggu klip manual",
  retry_scheduled: "job dijadwalkan ulang",
};

export const RUNNING_STATUSES: readonly JobStatus[] = [
  "queued",
  "analyzing",
  "script_generating",
  "storyboard_generating",
  "manual_assets_ready",
  "assembling",
  "asset_generating",
  "audio_generating",
  "rendering",
  "quality_check",
];

export const FINISHED_STATUSES: readonly JobStatus[] = ["completed", "cancelled"];

export const QUEUE_FILTER_STATUSES: Record<
  Exclude<QueueFilter, "semua">,
  readonly JobStatus[]
> = {
  berjalan: RUNNING_STATUSES,
  perhatian: ATTENTION_STATUSES,
  selesai: FINISHED_STATUSES,
};

export const QUEUE_FILTER_OPTIONS: readonly { value: QueueFilter; label: string }[] = [
  { value: "semua", label: "Semua" },
  { value: "berjalan", label: "Berjalan" },
  { value: "perhatian", label: "Perlu perhatian" },
  { value: "selesai", label: "Selesai" },
];

export function parseQueueFilter(value: string | null | undefined): QueueFilter {
  if (value === "berjalan" || value === "perhatian" || value === "selesai") {
    return value;
  }
  return "semua";
}
