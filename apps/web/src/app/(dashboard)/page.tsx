import type { Metadata } from "next";
import Link from "next/link";

import { JobList } from "@/components/job-list";
import { LogList } from "@/components/log-list";
import { EmptyBlock, ErrorState, SectionHeader } from "@/components/page-states";
import { requireAdmin } from "@/lib/auth";
import { formatCount, formatUnits } from "@/lib/format";
import { getOverview } from "@/lib/queries";

export const metadata: Metadata = { title: "Ringkasan" };

const SECTION_LINK_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center text-sm font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent";

type OverviewCounts = {
  activeSources: number;
  articles: number;
  openJobs: number;
  storedVideos: number;
};

function buildHeadline(
  counts: OverviewCounts,
  attention: { count: number; label: string }[],
): { headline: string; lead: string } {
  const attentionTotal = attention.reduce((total, item) => total + item.count, 0);

  if (attentionTotal > 0) {
    const detail = attention
      .map((item) => `${formatCount(item.count)} ${item.label}`)
      .join(", ");
    const rest =
      counts.openJobs > 0
        ? `Total ${formatCount(counts.openJobs)} job terbuka tercatat di antrean.`
        : "Tidak ada job terbuka lain di antrean.";
    return {
      headline: `${formatCount(attentionTotal)} job menunggu tindakan.`,
      lead: `Rinciannya: ${detail}. ${rest}`,
    };
  }

  if (counts.openJobs > 0) {
    return {
      headline: "Antrean berjalan tanpa yang perlu ditindak.",
      lead: `${formatCount(counts.openJobs)} job sedang berjalan atau menunggu giliran. Tidak ada job gagal, menunggu review, menunggu klip manual, atau dijadwalkan ulang.`,
    };
  }

  if (counts.articles === 0 && counts.activeSources === 0) {
    return {
      headline: "Meja produksi masih kosong.",
      lead: "Belum ada sumber RSS maupun artikel. Daftarkan feed di halaman Sumber agar artikel masuk dan antrean produksi terisi.",
    };
  }

  return {
    headline: "Tidak ada job di antrean.",
    lead: `${formatCount(counts.articles)} artikel tersimpan dan ${formatCount(counts.activeSources)} sumber RSS aktif. Job produksi akan muncul setelah artikel dinyatakan layak dan diantrekan.`,
  };
}

export default async function OverviewPage() {
  const { supabase } = await requireAdmin();
  const result = await getOverview(supabase);

  if (!result.ok) {
    return (
      <ErrorState
        title="Ringkasan gagal dimuat"
        message={result.message}
        hint="Pastikan migrasi Supabase sudah diterapkan, kunci API benar, dan email Anda ada di daftar admin."
        retryHref="/"
      />
    );
  }

  const { counts, attention, activeJobs, recentLogs, dailyCap, usageToday } = result.data;
  const { headline, lead } = buildHeadline(counts, attention);
  const attentionTotal = attention.reduce((total, item) => total + item.count, 0);

  const ledger = [
    { label: "Sumber RSS aktif", value: counts.activeSources },
    { label: "Artikel tersimpan", value: counts.articles },
    { label: "Job terbuka", value: counts.openJobs },
    { label: "Video tersimpan", value: counts.storedVideos },
  ];

  return (
    <>
      <section
        aria-labelledby="judul-ringkasan"
        className="grid gap-10 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] lg:gap-14"
      >
        <div>
          <p className="text-sm text-muted">Ringkasan meja</p>
          <h1
            id="judul-ringkasan"
            className="mt-2 max-w-3xl font-serif text-4xl leading-[1.08] font-medium text-ink sm:text-5xl lg:text-6xl"
          >
            {headline}
          </h1>
          <p className="mt-5 max-w-2xl text-lg leading-relaxed text-ink">{lead}</p>
        </div>

        <aside aria-labelledby="perlu-perhatian" className="border-t-2 border-ink pt-4">
          <h2 id="perlu-perhatian" className="text-sm font-semibold text-ink">
            Perlu perhatian
          </h2>
          {attentionTotal === 0 ? (
            <>
              <p className="mt-3 text-ink">Tidak ada job yang menunggu tindakan saat ini.</p>
              <p className="mt-1 text-sm text-muted">
                Job gagal, menunggu review, menunggu klip manual, atau dijadwalkan ulang akan muncul di sini.
              </p>
            </>
          ) : (
            <>
              <ul className="mt-2">
                {attention.map((item) => (
                  <li
                    key={item.status}
                    className="flex items-baseline justify-between gap-4 border-b border-rule py-2.5"
                  >
                    <span className="font-serif text-3xl font-medium text-ink tabular-nums">
                      {formatCount(item.count)}
                    </span>
                    <span className="text-right text-sm text-ink">{item.label}</span>
                  </li>
                ))}
              </ul>
              <Link
                href="/antrean?saring=perhatian"
                className="motion-safe-color mt-3 inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4 hover:text-ink active:text-accent-strong"
              >
                Lihat job yang perlu perhatian
              </Link>
            </>
          )}
        </aside>
      </section>

      <section aria-label="Angka meja saat ini" className="mt-12 border-y border-ink">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-5 py-5 sm:grid-cols-4 sm:gap-x-0 sm:gap-y-0 sm:divide-x sm:divide-rule">
          {ledger.map((item) => (
            <div key={item.label} className="sm:px-5 sm:first:pl-0 sm:last:pr-0">
              <dt className="text-sm text-muted">{item.label}</dt>
              <dd className="mt-1 font-serif text-4xl leading-none font-medium text-ink tabular-nums">
                {formatCount(item.value)}
              </dd>
            </div>
          ))}
        </dl>
        <div className="border-t border-rule py-3 text-sm text-muted">
          <p>
            Produksi hari ini <span className="tabular-nums text-ink">{counts.completedToday}</span>{" "}
            dari batas <span className="tabular-nums text-ink">{dailyCap || "tanpa batas"}</span>.
            Menunggu klip manual:{" "}
            <span className="tabular-nums text-ink">{counts.waitingManual}</span>.
          </p>
          {usageToday.length > 0 ? (
            <p className="mt-1">
              Pemakaian hari ini:{" "}
              {usageToday
                .map(
                  (usage) =>
                    `${usage.provider}/${usage.usageType} ${formatUnits(usage.units)} ${usage.unitLabel}`,
                )
                .join(", ")}
              .
            </p>
          ) : null}
        </div>
      </section>

      <div className="mt-12 grid gap-12 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] lg:gap-14">
        <section aria-labelledby="antrean-terkini">
          <SectionHeader
            id="antrean-terkini"
            title="Antrean terkini"
            action={
              <Link href="/antrean" className={SECTION_LINK_CLASS}>
                Buka antrean
              </Link>
            }
          />
          {activeJobs.length === 0 ? (
            <EmptyBlock title="Tidak ada job terbuka.">
              Job baru muncul di sini setelah artikel masuk tahap produksi.
            </EmptyBlock>
          ) : (
            <div className="mt-4">
              <JobList jobs={activeJobs} />
            </div>
          )}
        </section>

        <section aria-labelledby="aktivitas-terbaru">
          <SectionHeader
            id="aktivitas-terbaru"
            title="Aktivitas terbaru"
            action={
              <Link href="/aktivitas" className={SECTION_LINK_CLASS}>
                Buka log
              </Link>
            }
          />
          {recentLogs.length === 0 ? (
            <EmptyBlock title="Belum ada log aktivitas.">
              Worker menulis log saat mengklaim job, berpindah tahap, atau gagal.
            </EmptyBlock>
          ) : (
            <div className="mt-4">
              <LogList logs={recentLogs} />
            </div>
          )}
        </section>
      </div>

      <section
        aria-labelledby="cakupan-fase-1"
        className="mt-14 border-t border-rule pt-6 text-sm leading-relaxed text-muted"
      >
        <h2 id="cakupan-fase-1" className="font-semibold text-ink">
          Cakupan fase
        </h2>
        <p className="mt-2 max-w-3xl">
          Yang sudah aktif: login admin, antrean job dengan lease, retry otomatis dengan backoff,
          log aktivitas, pengambilan RSS dengan batas harian, impor historis, mesin konten AI
          (analisis, script, storyboard, review), pipeline media otomatis (gambar AI dan motion
          graphic, Edge TTS, subtitle, musik latar, render ffmpeg, QC, upload R2, library video,
          dan retensi), mode semi auto dengan unggahan klip manual, serta pemantauan kuota, batas
          harian, dan kill switch.
        </p>
      </section>
    </>
  );
}
