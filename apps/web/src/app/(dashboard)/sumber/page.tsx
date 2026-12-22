import type { Metadata } from "next";

import { EmptyBlock, ErrorState, SectionHeader } from "@/components/page-states";
import { IngestionRunStatusTag, SourceHealthTag } from "@/components/tags";
import { requireAdmin } from "@/lib/auth";
import { formatCount, formatDateTime } from "@/lib/format";
import { INGESTION_TRIGGER_LABEL } from "@/lib/labels";
import { getIngestionRuns, getSources } from "@/lib/queries";

import { AddSourceForm, ImportHistoryForm, PollButton, SourceRowActions } from "./forms";

export const metadata: Metadata = { title: "Sumber RSS" };

export default async function SourcesPage() {
  const { supabase } = await requireAdmin();
  const [sourcesResult, runsResult] = await Promise.all([
    getSources(supabase),
    getIngestionRuns(supabase),
  ]);

  if (!sourcesResult.ok) {
    return (
      <ErrorState
        title="Sumber RSS gagal dimuat"
        message={sourcesResult.message}
        hint="Pastikan migrasi Supabase sudah diterapkan dan koneksi database berjalan."
        retryHref="/sumber"
      />
    );
  }
  if (!runsResult.ok) {
    return (
      <ErrorState
        title="Riwayat pengambilan gagal dimuat"
        message={runsResult.message}
        hint="Pastikan migrasi Fase 2 sudah diterapkan."
        retryHref="/sumber"
      />
    );
  }

  const sources = sourcesResult.data;
  const runs = runsResult.data;

  return (
    <>
      <h1 className="font-serif text-4xl font-medium text-ink sm:text-5xl">Sumber RSS</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-ink">
        Kelola feed yang dipantau, picu pengambilan manual, dan impor arsip historis. Polling
        otomatis berjalan setiap hari pukul 06:00 WIB lewat job terjadwal.
      </p>

      <section aria-labelledby="daftar-sumber" className="mt-10">
        <SectionHeader
          id="daftar-sumber"
          title="Sumber terdaftar"
          action={<PollButton />}
        />
        {sources.length === 0 ? (
          <EmptyBlock title="Belum ada sumber RSS.">
            Tambahkan feed pertama di formulir di bawah. Polling harian hanya mengambil maksimal 5
            artikel per hari WIB, tanpa judul berawalan &quot;Video:&quot;.
          </EmptyBlock>
        ) : (
          <ul className="mt-2">
            {sources.map((source) => (
              <li key={source.id} className="border-b border-rule py-5">
                <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2">
                  <div className="min-w-0">
                    <p className="font-medium text-ink">
                      {source.name}
                      {source.enabled ? null : (
                        <span className="ml-2 text-sm font-normal text-muted">(nonaktif)</span>
                      )}
                    </p>
                    <p className="mt-0.5 break-all text-sm text-muted">{source.feed_url}</p>
                    {source.feed_title ? (
                      <p className="mt-0.5 text-sm text-muted">Judul feed: {source.feed_title}</p>
                    ) : null}
                  </div>
                  <SourceHealthTag health={source.health_status} />
                </div>

                <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-sm text-muted">
                  <div>
                    <dt className="inline">Sinkron terakhir: </dt>
                    <dd className="inline text-ink">{formatDateTime(source.last_synced_at)}</dd>
                  </div>
                  <div>
                    <dt className="inline">Item feed: </dt>
                    <dd className="inline text-ink">{formatCount(source.feed_item_count ?? 0)}</dd>
                  </div>
                  <div>
                    <dt className="inline">Arsip terdeteksi sampai: </dt>
                    <dd className="inline text-ink">{formatDateTime(source.archive_oldest_at)}</dd>
                  </div>
                </dl>

                {source.last_error ? (
                  <p
                    role="status"
                    className="mt-2 max-w-3xl border-l-2 border-accent pl-3 text-sm break-words text-accent"
                  >
                    {source.last_error}
                  </p>
                ) : null}

                <SourceRowActions source={source} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="tambah-sumber" className="mt-12">
        <SectionHeader id="tambah-sumber" title="Tambah sumber" />
        <AddSourceForm />
      </section>

      <section aria-labelledby="impor-historis" className="mt-12">
        <SectionHeader id="impor-historis" title="Impor historis" />
        <ImportHistoryForm sources={sources} />
      </section>

      <section aria-labelledby="riwayat-pengambilan" className="mt-12">
        <SectionHeader id="riwayat-pengambilan" title="Riwayat pengambilan" />
        {runs.length === 0 ? (
          <EmptyBlock title="Belum ada pengambilan yang tercatat.">
            Setiap polling terjadwal, permintaan manual, atau impor historis tercatat di sini
            beserta jumlah artikel yang diimpor, dilewati, dan gagal.
          </EmptyBlock>
        ) : (
          <ul className="mt-2">
            {runs.map((run) => (
              <li key={run.id} className="border-b border-rule py-4">
                <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2">
                  <p className="text-ink">
                    <span className="font-medium">{INGESTION_TRIGGER_LABEL[run.trigger]}</span>
                    <span className="text-muted"> · {run.sourceName ?? "semua sumber"}</span>
                  </p>
                  <IngestionRunStatusTag status={run.status} />
                </div>
                <p className="mt-1 text-sm text-muted">
                  {formatDateTime(run.created_at)}
                  {run.range_from && run.range_to
                    ? ` · rentang ${run.range_from} s.d. ${run.range_to}`
                    : ""}
                </p>
                <p className="mt-1 text-sm text-ink">
                  {formatCount(run.items_imported)} diimpor ·{" "}
                  {formatCount(run.items_skipped_duplicate)} duplikat ·{" "}
                  {formatCount(run.items_skipped_cap)} kena batas harian ·{" "}
                  {formatCount(run.items_skipped_video)} video dilewati ·{" "}
                  {formatCount(run.items_failed)} gagal
                </p>
                {run.error ? (
                  <p className="mt-1 max-w-3xl border-l-2 border-accent pl-3 text-sm break-words text-accent">
                    {run.error}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
