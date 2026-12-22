import type {
  ArticleStatus,
  EligibilityStatus,
  ExtractionStatus,
  IngestionRunStatus,
  IngestionTrigger,
  JobStatus,
  LogLevel,
  ManualAssetStatus,
  ProductionMode,
  QcStatus,
  ScriptStatus,
  SourceHealth,
  VisualType,
} from "./types";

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
  approved: { label: "Disetujui, siap produksi", tone: "done" },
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
  "approved",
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

export const SOURCE_HEALTH_META: Record<SourceHealth, { label: string; tone: Tone }> = {
  unknown: { label: "Belum dicek", tone: "neutral" },
  healthy: { label: "Sehat", tone: "done" },
  degraded: { label: "Terganggu", tone: "attention" },
  error: { label: "Galat", tone: "danger" },
};

export const ARTICLE_STATUS_META: Record<ArticleStatus, { label: string; tone: Tone }> = {
  discovered: { label: "Ditemukan", tone: "neutral" },
  extracting: { label: "Ekstraksi", tone: "active" },
  extracted: { label: "Terekstrak", tone: "done" },
  analyzing: { label: "Dianalisis", tone: "active" },
  eligible: { label: "Layak", tone: "done" },
  rejected: { label: "Ditolak", tone: "neutral" },
  queued: { label: "Diantrekan", tone: "active" },
  duplicate: { label: "Duplikat", tone: "neutral" },
  extraction_failed: { label: "Ekstraksi gagal", tone: "danger" },
  analysis_failed: { label: "Analisis gagal", tone: "danger" },
};

export const EXTRACTION_STATUS_META: Record<ExtractionStatus, { label: string; tone: Tone }> = {
  pending: { label: "Menunggu ekstraksi", tone: "neutral" },
  extracting: { label: "Sedang ekstraksi", tone: "active" },
  extracted: { label: "Terekstrak", tone: "done" },
  failed: { label: "Ekstraksi gagal", tone: "danger" },
};

export const INGESTION_TRIGGER_LABEL: Record<IngestionTrigger, string> = {
  scheduled: "Terjadwal",
  manual: "Manual",
  historical: "Historis",
};

export const INGESTION_RUN_STATUS_META: Record<IngestionRunStatus, { label: string; tone: Tone }> = {
  queued: { label: "Menunggu worker", tone: "neutral" },
  running: { label: "Berjalan", tone: "active" },
  completed: { label: "Selesai", tone: "done" },
  failed: { label: "Gagal", tone: "danger" },
  cancelled: { label: "Dibatalkan", tone: "neutral" },
};

export const SCRIPT_STATUS_META: Record<ScriptStatus, { label: string; tone: Tone }> = {
  draft: { label: "Draf, menunggu review", tone: "attention" },
  approved: { label: "Disetujui", tone: "done" },
  rejected: { label: "Ditolak", tone: "danger" },
};

export const ELIGIBILITY_STATUS_META: Record<
  EligibilityStatus,
  { label: string; tone: Tone }
> = {
  pending: { label: "Menunggu analisis", tone: "neutral" },
  eligible: { label: "Layak diproduksi", tone: "done" },
  rejected: { label: "Ditolak", tone: "danger" },
};

export const VISUAL_TYPE_LABEL: Record<VisualType, string> = {
  ai_image: "Gambar AI",
  motion_graphic: "Motion graphic",
  manual_clip: "Klip manual",
};

export const MANUAL_ASSET_STATUS_META: Record<
  ManualAssetStatus,
  { label: string; tone: Tone }
> = {
  pending: { label: "Menunggu klip", tone: "neutral" },
  uploaded: { label: "Terunggah, menunggu validasi", tone: "active" },
  validated: { label: "Klip tervalidasi", tone: "done" },
  rejected: { label: "Klip ditolak", tone: "danger" },
};

export const QC_STATUS_META: Record<QcStatus, { label: string; tone: Tone }> = {
  pending: { label: "Menunggu QC", tone: "neutral" },
  passed: { label: "Lolos QC", tone: "done" },
  failed: { label: "QC gagal", tone: "danger" },
};

export type VideoAvailability = "available" | "deleted";

export const VIDEO_AVAILABILITY_META: Record<
  VideoAvailability,
  { label: string; tone: Tone }
> = {
  available: { label: "Tersedia di R2", tone: "done" },
  deleted: { label: "Dihapus oleh retensi", tone: "neutral" },
};

export function videoAvailability(video: { deleted_at: string | null }): VideoAvailability {
  return video.deleted_at ? "deleted" : "available";
}

export type VideoSort = "terbaru" | "terlama";

export const VIDEO_SORT_OPTIONS: readonly { value: VideoSort; label: string }[] = [
  { value: "terbaru", label: "Terbaru di atas" },
  { value: "terlama", label: "Terlama di atas" },
];

export function parseVideoSort(value: string | null | undefined): VideoSort {
  return value === "terlama" ? "terlama" : "terbaru";
}

export const MEDIA_ASSET_TYPE_LABEL: Record<string, string> = {
  ai_image: "Gambar AI",
  motion_graphic: "Motion graphic",
  manual_clip: "Klip manual",
  voiceover: "Voice-over",
  subtitle: "Subtitle",
  music: "Musik latar",
  thumbnail: "Thumbnail",
};

const PROVIDER_LABELS: Record<string, string> = {
  gemini: "Gemini",
  workers_ai: "Workers AI",
  pollinations: "Pollinations",
  ai_horde: "AI Horde",
  edge_tts: "Edge TTS",
  piper: "Piper",
  northflank: "Northflank",
  r2: "Cloudflare R2",
  ffmpeg: "ffmpeg",
  pixabay: "Pixabay",
};

export function providerLabel(value: string): string {
  return PROVIDER_LABELS[value] ?? value;
}

export const USAGE_TYPE_LABEL: Record<string, string> = {
  gemini_request: "Request teks",
  image: "Gambar",
  tts: "Karakter suara",
  music: "Trek musik",
  render: "Render video",
};
