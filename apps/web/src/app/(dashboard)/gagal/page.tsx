import type { Metadata } from "next";
import Link from "next/link";

import { JobList } from "@/components/job-list";
import { ErrorState } from "@/components/page-states";
import { requireAdmin } from "@/lib/auth";
import { getFailedJobs } from "@/lib/queries";

export const metadata: Metadata = { title: "Job gagal" };

export default async function FailedJobsPage() {
  const { supabase } = await requireAdmin();
  const result = await getFailedJobs(supabase);

  if (!result.ok) {
    return (
      <ErrorState
        title="Job gagal tidak dapat dimuat"
        message={result.message}
        hint="Pastikan migrasi Supabase sudah diterapkan dan koneksi database berjalan."
        retryHref="/gagal"
      />
    );
  }

  const jobs = result.data;

  return (
    <>
      <h1 className="font-serif text-4xl font-medium text-ink sm:text-5xl">Job gagal</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-ink">
        Job yang berhenti setelah percobaan ulang habis. Retur melanjutkan dari tahap terakhir
        yang tersimpan, bukan dari awal.
      </p>

      {jobs.length === 0 ? (
        <div className="mt-6 border-b border-rule py-6">
          <p className="font-medium text-ink">Tidak ada job gagal.</p>
          <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted">
            Job yang gagal sementara dijadwalkan ulang otomatis dengan backoff. Job muncul di sini
            hanya setelah percobaan ulangnya habis atau gagal permanen.
          </p>
          <Link
            href="/antrean"
            className="motion-safe-color mt-2 inline-flex min-h-11 items-center text-sm font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent"
          >
            Buka antrean produksi
          </Link>
        </div>
      ) : (
        <div className="mt-6">
          <JobList jobs={jobs} actions />
        </div>
      )}
    </>
  );
}
