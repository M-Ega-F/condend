import type { Metadata } from "next";
import Link from "next/link";

import { JobList } from "@/components/job-list";
import { ErrorState } from "@/components/page-states";
import { requireAdmin } from "@/lib/auth";
import { formatCount } from "@/lib/format";
import { parseQueueFilter, QUEUE_FILTER_OPTIONS, type QueueFilter } from "@/lib/labels";
import { getJobs } from "@/lib/queries";

export const metadata: Metadata = { title: "Antrean produksi" };

const EMPTY_COPY: Record<QueueFilter, { title: string; body: string }> = {
  semua: {
    title: "Belum ada job produksi.",
    body: "Job muncul di sini setelah artikel dinyatakan layak dan diantrekan dari halaman Artikel, atau setelah worker menyelesaikan analisis otomatis.",
  },
  berjalan: {
    title: "Tidak ada job yang sedang berjalan.",
    body: "Job yang menunggu antrean, diproses, atau sedang dirender akan tampil di sini.",
  },
  perhatian: {
    title: "Tidak ada job yang perlu perhatian.",
    body: "Job gagal, menunggu review, menunggu klip manual, atau dijadwalkan ulang akan tampil di sini.",
  },
  selesai: {
    title: "Belum ada job yang selesai.",
    body: "Job berstatus selesai atau dibatalkan akan tampil di sini.",
  },
};

export default async function QueuePage({
  searchParams,
}: {
  searchParams: Promise<{ saring?: string | string[] }>;
}) {
  const { supabase } = await requireAdmin();
  const params = await searchParams;
  const filter = parseQueueFilter(typeof params.saring === "string" ? params.saring : undefined);

  const result = await getJobs(supabase, filter);
  if (!result.ok) {
    return (
      <ErrorState
        title="Antrean gagal dimuat"
        message={result.message}
        hint="Pastikan migrasi Supabase sudah diterapkan dan koneksi database berjalan."
        retryHref={filter === "semua" ? "/antrean" : `/antrean?saring=${filter}`}
      />
    );
  }

  const { counts, jobs, totalInView } = result.data;

  return (
    <>
      <h1 className="font-serif text-4xl font-medium text-ink sm:text-5xl">Antrean produksi</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-ink">
        Semua job video, terbaru di atas. Saring untuk melihat yang sedang berjalan atau butuh tindakan.
      </p>

      <nav aria-label="Saring antrean" className="mt-6 flex flex-wrap gap-x-6 border-b border-rule">
        {QUEUE_FILTER_OPTIONS.map((option) => {
          const active = option.value === filter;
          const href = option.value === "semua" ? "/antrean" : `/antrean?saring=${option.value}`;
          return (
            <Link
              key={option.value}
              href={href}
              aria-current={active ? "page" : undefined}
              className={`motion-safe-color -mb-px inline-flex min-h-11 items-center gap-2 border-b-[3px] pt-1 text-sm ${
                active
                  ? "border-accent font-semibold text-ink active:text-accent-strong"
                  : "border-transparent text-muted hover:border-rule-strong hover:text-ink active:text-accent"
              }`}
            >
              {option.label}
              <span className="text-xs tabular-nums text-muted">{formatCount(counts[option.value])}</span>
            </Link>
          );
        })}
      </nav>

      {totalInView > jobs.length ? (
        <p className="mt-4 text-sm text-muted">
          Menampilkan {formatCount(jobs.length)} job terbaru dari total {formatCount(totalInView)} job pada saringan ini.
        </p>
      ) : null}

      {jobs.length === 0 ? (
        <div className="border-b border-rule py-6">
          <p className="font-medium text-ink">{EMPTY_COPY[filter].title}</p>
          <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted">{EMPTY_COPY[filter].body}</p>
          {filter !== "semua" ? (
            <Link
              href="/antrean"
              className="motion-safe-color mt-2 inline-flex min-h-11 items-center text-sm font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent"
            >
              Lihat semua job
            </Link>
          ) : null}
        </div>
      ) : (
        <div className="mt-6">
          <JobList jobs={jobs} actions />
        </div>
      )}
    </>
  );
}
