import {
  JOB_STATUS_META,
  LOG_LEVEL_META,
  type Tone,
} from "@/lib/labels";
import type { JobStatus, LogLevel } from "@/lib/types";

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

function Tag({ label, tone }: { label: string; tone: Tone }) {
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
