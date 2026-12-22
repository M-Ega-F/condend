import {
  ARTICLE_STATUS_META,
  EXTRACTION_STATUS_META,
  INGESTION_RUN_STATUS_META,
  JOB_STATUS_META,
  LOG_LEVEL_META,
  MANUAL_ASSET_STATUS_META,
  QC_STATUS_META,
  SOURCE_HEALTH_META,
  VIDEO_AVAILABILITY_META,
  videoAvailability,
  type Tone,
} from "@/lib/labels";
import type {
  ArticleStatus,
  ExtractionStatus,
  IngestionRunStatus,
  JobStatus,
  LogLevel,
  ManualAssetStatus,
  QcStatus,
  SourceHealth,
} from "@/lib/types";

const TONE_TEXT: Record<Tone, string> = {
  neutral: "text-muted",
  active: "text-ink",
  attention: "text-warn",
  danger: "text-accent",
  done: "text-ok",
};

const TONE_MARKER: Record<Tone, string> = {
  neutral: "bg-rule-strong",
  active: "bg-ink",
  attention: "bg-warn",
  danger: "bg-accent",
  done: "bg-ok",
};

export function Tag({ label, tone }: { label: string; tone: Tone }) {
  return (
    <span className={`inline-flex items-center gap-1.5 text-sm font-medium ${TONE_TEXT[tone]}`}>
      <span aria-hidden="true" className={`size-2 shrink-0 ${TONE_MARKER[tone]}`} />
      {label}
    </span>
  );
}

export function JobStatusTag({ status }: { status: JobStatus }) {
  const meta = JOB_STATUS_META[status] ?? { label: status, tone: "neutral" as const };
  return <Tag label={meta.label} tone={meta.tone} />;
}

export function LogLevelTag({ level }: { level: LogLevel }) {
  const meta = LOG_LEVEL_META[level] ?? { label: level, tone: "neutral" as const };
  return <Tag label={meta.label} tone={meta.tone} />;
}

export function SourceHealthTag({ health }: { health: SourceHealth }) {
  const meta = SOURCE_HEALTH_META[health] ?? { label: health, tone: "neutral" as const };
  return <Tag label={meta.label} tone={meta.tone} />;
}

export function ArticleStatusTag({ status }: { status: ArticleStatus }) {
  const meta = ARTICLE_STATUS_META[status] ?? { label: status, tone: "neutral" as const };
  return <Tag label={meta.label} tone={meta.tone} />;
}

export function ExtractionStatusTag({ status }: { status: ExtractionStatus }) {
  const meta = EXTRACTION_STATUS_META[status] ?? { label: status, tone: "neutral" as const };
  return <Tag label={meta.label} tone={meta.tone} />;
}

export function IngestionRunStatusTag({ status }: { status: IngestionRunStatus }) {
  const meta = INGESTION_RUN_STATUS_META[status] ?? { label: status, tone: "neutral" as const };
  return <Tag label={meta.label} tone={meta.tone} />;
}

export function QcStatusTag({ status }: { status: QcStatus }) {
  const meta = QC_STATUS_META[status] ?? { label: status, tone: "neutral" as const };
  return <Tag label={meta.label} tone={meta.tone} />;
}

export function ManualAssetStatusTag({ status }: { status: ManualAssetStatus }) {
  const meta = MANUAL_ASSET_STATUS_META[status] ?? {
    label: status,
    tone: "neutral" as const,
  };
  return <Tag label={meta.label} tone={meta.tone} />;
}

export function VideoAvailabilityTag({ video }: { video: { deleted_at: string | null } }) {
  const meta = VIDEO_AVAILABILITY_META[videoAvailability(video)];
  return <Tag label={meta.label} tone={meta.tone} />;
}
