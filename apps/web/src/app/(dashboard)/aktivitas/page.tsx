import type { Metadata } from "next";
import Link from "next/link";

import { LogList } from "@/components/log-list";
import { ErrorState } from "@/components/page-states";
import { requireAdmin } from "@/lib/auth";
import { getLogs, parseLogFilters } from "@/lib/queries";

export const metadata: Metadata = { title: "Log aktivitas" };

const INPUT_CLASS =
  "mt-1.5 block min-h-11 w-full rounded-[3px] border border-rule-strong bg-surface px-3 py-2 text-base text-ink placeholder:text-muted hover:border-ink focus:border-ink";
const LABEL_CLASS = "block text-sm font-medium text-ink";
const BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent";

export default async function ActivityPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { supabase } = await requireAdmin();
  const params = await searchParams;
  const filters = parseLogFilters(params);
  const result = await getLogs(supabase, filters);
  const hasFilters = Boolean(filters.level || filters.stage || filters.provider);

  return (
    <>
      <h1 className="font-serif text-4xl font-medium text-ink sm:text-5xl">Log aktivitas</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-ink">
        Catatan tahapan dari worker dan pipeline, terbaru di atas. Saring berdasarkan level, tahap,
        atau provider. Menampilkan hingga 50 entri terakhir.
      </p>

      <form
        method="get"
        action="/aktivitas"
        className="mt-6 grid gap-4 border-y border-rule py-4 sm:grid-cols-2 lg:grid-cols-4 lg:items-end"
      >
        <div>
          <label htmlFor="log-level" className={LABEL_CLASS}>
            Level
          </label>
          <select id="log-level" name="level" defaultValue={filters.level} className={INPUT_CLASS}>
            <option value="">Semua level</option>
            <option value="debug">Debug</option>
            <option value="info">Info</option>
            <option value="warning">Peringatan</option>
            <option value="error">Galat</option>
          </select>
        </div>
        <div>
          <label htmlFor="log-stage" className={LABEL_CLASS}>
            Tahap
          </label>
          <input
            id="log-stage"
            name="stage"
            type="text"
            defaultValue={filters.stage}
            placeholder="rendering"
            className={INPUT_CLASS}
          />
        </div>
        <div>
          <label htmlFor="log-provider" className={LABEL_CLASS}>
            Provider
          </label>
          <input
            id="log-provider"
            name="provider"
            type="text"
            defaultValue={filters.provider}
            placeholder="gemini"
            className={INPUT_CLASS}
          />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" className={BUTTON_CLASS}>
            Terapkan filter
          </button>
          {hasFilters ? (
            <Link
              href="/aktivitas"
              className="motion-safe-color inline-flex min-h-11 items-center text-sm font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent"
            >
              Reset
            </Link>
          ) : null}
        </div>
      </form>

      {!result.ok ? (
        <ErrorState
          title="Log aktivitas gagal dimuat"
          message={result.message}
          hint="Pastikan migrasi Supabase sudah diterapkan dan koneksi database berjalan."
          retryHref="/aktivitas"
        />
      ) : result.data.length === 0 ? (
        <div className="mt-6 border-b border-rule py-6">
          <p className="font-medium text-ink">
            {hasFilters ? "Tidak ada log yang cocok dengan filter." : "Belum ada log aktivitas."}
          </p>
          <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted">
            {hasFilters
              ? "Longgarkan atau reset filter untuk melihat entri lain. Stage dan provider dicocokkan sebagian."
              : "Worker menulis log saat mengklaim job, berpindah tahap, atau gagal. Setelah job pertama diproses, jejaknya muncul di sini."}
          </p>
        </div>
      ) : (
        <div className="mt-8">
          <LogList logs={result.data} />
        </div>
      )}
    </>
  );
}
