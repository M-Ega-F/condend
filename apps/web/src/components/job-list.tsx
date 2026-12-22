import Link from "next/link";

import { formatDateTime, shortId } from "@/lib/format";
import { PRODUCTION_MODE_LABEL } from "@/lib/labels";
import type { JobListItem } from "@/lib/queries";
import { ProgressBar } from "./progress-bar";
import { JobStatusTag } from "./tags";

export function JobList({ jobs }: { jobs: JobListItem[] }) {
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
          </li>
        );
      })}
    </ul>
  );
}
