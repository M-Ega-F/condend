import Link from "next/link";

import {
  cancelJobAction,
  retryJobAction,
} from "@/app/(dashboard)/actions";
import { formatDateTime, shortId } from "@/lib/format";
import { PRODUCTION_MODE_LABEL } from "@/lib/labels";
import type { JobListItem } from "@/lib/queries";
import type { JobStatus } from "@/lib/types";
import { ProgressBar } from "./progress-bar";
import { JobStatusTag } from "./tags";

const RETRYABLE_STATUSES: readonly JobStatus[] = ["failed", "cancelled", "retry_scheduled"];
const FINISHED_STATUSES: readonly JobStatus[] = ["completed", "failed", "cancelled"];
const ACTION_BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent";

export function JobList({ jobs, actions = false }: { jobs: JobListItem[]; actions?: boolean }) {
  return (
    <ul className="divide-y divide-rule">
      {jobs.map((job) => {
        const title = job.articleTitle ?? "(Artikel tidak ditemukan)";
        const retryNote =
          job.retry_count > 0
            ? `Percobaan ulang ke-${job.retry_count} dari ${job.max_retries}`
            : null;

        return (
          <li
            key={job.id}
            className="grid gap-x-8 gap-y-3 py-5 first:pt-1 sm:grid-cols-[minmax(0,1fr)_14rem]"
          >
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <JobStatusTag status={job.status} />
                <span className="text-xs text-muted">
                  Job <span className="font-mono text-ink">{shortId(job.id)}</span>
                </span>
                <span className="text-xs text-muted">
                  {PRODUCTION_MODE_LABEL[job.production_mode] ?? job.production_mode}
                </span>
              </div>
              <p className="mt-2 break-words font-serif text-xl leading-snug font-medium text-ink">
                <Link
                  href={`/antrean/${job.id}`}
                  className="motion-safe-color underline decoration-transparent underline-offset-4 hover:decoration-rule-strong active:text-accent"
                >
                  {title}
                </Link>
              </p>
              <p className="mt-1 text-sm text-muted">
                Tahap <span className="font-mono text-xs text-ink">{job.current_stage || "belum ada"}</span>
                {" · "}Diperbarui {formatDateTime(job.updated_at)}
              </p>
              {retryNote ? <p className="mt-1 text-xs text-warn">{retryNote}</p> : null}
            </div>

            <div className="min-w-0">
              <ProgressBar value={job.progress} label={`Kemajuan job ${title}`} />
              {job.lease_owner ? (
                <p className="mt-2 break-words text-xs text-muted">
                  Dipegang <span className="font-mono text-ink">{job.lease_owner}</span>
                  {job.lease_expires_at
                    ? `, lease sampai ${formatDateTime(job.lease_expires_at)}`
                    : ""}
                </p>
              ) : null}
            </div>

            {job.last_error ? (
              <p className="break-words border-l-2 border-accent pl-3 text-sm text-accent sm:col-span-2">
                <span className="font-medium">Galat terakhir:</span> {job.last_error}
              </p>
            ) : null}

            {actions ? (
              <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
                {RETRYABLE_STATUSES.includes(job.status) ? (
                  <form action={retryJobAction}>
                    <input type="hidden" name="job_id" value={job.id} />
                    <button type="submit" className={ACTION_BUTTON_CLASS}>
                      Retur job
                    </button>
                  </form>
                ) : null}
                {!FINISHED_STATUSES.includes(job.status) ? (
                  <form action={cancelJobAction}>
                    <input type="hidden" name="job_id" value={job.id} />
                    <button type="submit" className={ACTION_BUTTON_CLASS}>
                      Batalkan job
                    </button>
                  </form>
                ) : null}
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
