import { formatDateTime, shortId } from "@/lib/format";
import type { LogRow } from "@/lib/types";
import { LogLevelTag } from "./tags";

export function LogList({ logs }: { logs: LogRow[] }) {
  return (
    <ol className="divide-y divide-rule">
      {logs.map((log) => (
        <li
          key={log.id}
          className="grid gap-x-6 gap-y-1 py-4 first:pt-1 sm:grid-cols-[10.5rem_minmax(0,1fr)]"
        >
          <time dateTime={log.created_at} className="text-sm tabular-nums text-muted">
            {formatDateTime(log.created_at)}
          </time>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <LogLevelTag level={log.level} />
              <span className="font-mono text-xs break-all text-muted">{log.stage}</span>
              {log.provider ? (
                <span className="text-xs text-muted">
                  lewat <span className="font-mono">{log.provider}</span>
                </span>
              ) : null}
            </div>
            <p className="mt-1 break-words text-ink">{log.message}</p>
            {log.job_id ? (
              <p className="mt-1 text-xs text-muted">
                Job <span className="font-mono text-ink">{shortId(log.job_id)}</span>
              </p>
            ) : null}
          </div>
        </li>
      ))}
    </ol>
  );
}
