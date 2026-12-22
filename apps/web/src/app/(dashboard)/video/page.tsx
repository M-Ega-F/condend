import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";

import { EmptyBlock, ErrorState } from "@/components/page-states";
import { QcStatusTag, VideoAvailabilityTag } from "@/components/tags";
import { requireAdmin } from "@/lib/auth";
import { formatCount, formatDateTime, formatDuration, formatFileSize } from "@/lib/format";
import { PRODUCTION_MODE_LABEL, VIDEO_SORT_OPTIONS } from "@/lib/labels";
import {
  getVideoLibrary,
  parseVideoLibraryFilters,
  type VideoLibraryFilters,
  type VideoLibraryItem,
} from "@/lib/queries";

export const metadata: Metadata = { title: "Library video" };

const INPUT_CLASS =
  "mt-1.5 block min-h-11 w-full rounded-[3px] border border-rule-strong bg-surface px-3 py-2 text-base text-ink placeholder:text-muted hover:border-ink focus:border-ink";
const LABEL_CLASS = "block text-sm font-medium text-ink";
const BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-accent bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink hover:border-accent-strong hover:bg-accent-strong active:border-ink active:bg-ink active:text-paper";
const QUIET_LINK_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent";
const TEXT_LINK_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center text-sm font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent";

function hasActiveFilters(filters: VideoLibraryFilters): boolean {
  return Boolean(
    filters.q ||
      filters.category ||
      filters.source ||
      filters.mode ||
      filters.qc ||
      filters.retention ||
      filters.sort !== "terbaru",
  );
}

function VideoRow({ video }: { video: VideoLibraryItem }) {
  const title = video.articleTitle ?? "(Artikel tidak ditemukan)";
  const available = !video.deleted_at;
  const hasFile = available && Boolean(video.storage_key);

  return (
    <li className="grid gap-4 border-b border-rule py-6 first:pt-2 sm:grid-cols-[6.5rem_minmax(0,1fr)] sm:gap-6">
      <div className="w-24 sm:w-full">
        {video.thumbnail_key ? (
          <Image
            src={`/api/videos/${video.id}/thumbnail`}
            alt=""
            width={108}
            height={192}
            unoptimized
            className="aspect-[9/16] w-full rounded-[3px] border border-rule bg-surface object-cover"
          />
        ) : (
          <div className="flex aspect-[9/16] w-full items-center justify-center rounded-[3px] border border-rule bg-surface p-2 text-center text-xs leading-snug text-muted">
            Tanpa thumbnail
          </div>
        )}
      </div>

      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <QcStatusTag status={video.qc_status} />
          <VideoAvailabilityTag video={video} />
          {video.productionMode ? (
            <span className="text-xs text-muted">
              {PRODUCTION_MODE_LABEL[video.productionMode] ?? video.productionMode}
            </span>
          ) : null}
        </div>

        <p className="font-serif text-xl leading-snug font-medium text-ink">
          <Link
            href={`/video/${video.id}`}
            className="motion-safe-color inline-flex min-h-11 items-center py-1 font-serif text-xl leading-snug font-medium text-ink underline decoration-transparent underline-offset-4 hover:decoration-rule-strong active:text-accent"
          >
            {title}
          </Link>
        </p>

        <p className="mt-1 text-sm text-muted">
          {video.sourceName ?? "sumber tidak diketahui"}
          {video.sourceCategory ? ` · ${video.sourceCategory}` : ""} · durasi{" "}
          <span className="tabular-nums text-ink">{formatDuration(video.duration_seconds)}</span>
          {" · "}ukuran{" "}
          <span className="tabular-nums text-ink">{formatFileSize(video.file_size_bytes)}</span>
          {" · "}dibuat {formatDateTime(video.created_at)}
        </p>

        {video.qc_status === "failed" ? (
          <p className="mt-2 max-w-2xl border-l-2 border-accent pl-3 text-sm break-words text-accent">
            <span className="font-medium">QC gagal:</span>{" "}
            {video.qc_details.summary ??
              video.qc_details.failed_checks?.join(", ") ??
              "periksa detail QC di halaman video."}
          </p>
        ) : null}

        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
          <Link href={`/video/${video.id}`} className={TEXT_LINK_CLASS}>
            Buka detail
          </Link>
          {hasFile ? (
            <>
              <a
                href={`/api/videos/${video.id}/file`}
                target="_blank"
                rel="noreferrer"
                className={TEXT_LINK_CLASS}
              >
                Tonton video
              </a>
              <a href={`/api/videos/${video.id}/file?download=1`} className={TEXT_LINK_CLASS}>
                Unduh MP4
              </a>
            </>
          ) : (
            <span className="text-sm text-muted">
              File video sudah dihapus oleh retensi; metadata dan thumbnail tetap tersimpan.
            </span>
          )}
          {hasFile && video.subtitle_key ? (
            <a
              href={`/api/videos/${video.id}/subtitle?download=1`}
              className={TEXT_LINK_CLASS}
            >
              Unduh SRT
            </a>
          ) : null}
          <Link href={`/antrean/${video.job_id}`} className={TEXT_LINK_CLASS}>
            Lihat job
          </Link>
        </div>
      </div>
    </li>
  );
}

export default async function VideoLibraryPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { supabase } = await requireAdmin();
  const params = await searchParams;
  const filters = parseVideoLibraryFilters(params);
  const result = await getVideoLibrary(supabase, filters);

  if (!result.ok) {
    return (
      <ErrorState
        title="Library video gagal dimuat"
        message={result.message}
        hint="Pastikan migrasi Fase 4 sudah diterapkan dan koneksi database berjalan."
        retryHref="/video"
      />
    );
  }

  const { videos, totalAll, totalInView, categories, sources, retentionDays } = result.data;
  const filtered = hasActiveFilters(filters);

  return (
    <>
      <h1 className="font-serif text-4xl font-medium text-ink sm:text-5xl">Library video</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-ink">
        Video hasil pipeline media otomatis: pratinjau, unduh MP4 dan SRT, periksa QC, atau buka
        ulang script, storyboard, dan log. File video disimpan di R2 lalu dihapus otomatis setelah{" "}
        <span className="font-medium text-ink">{formatCount(retentionDays)} hari</span> atau setelah
        publish; thumbnail, metadata, script, dan storyboard tetap tersimpan.
      </p>

      <form
        action="/video"
        method="get"
        aria-label="Cari dan saring video"
        className="mt-8 border-y border-ink py-5"
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="sm:col-span-2">
            <label htmlFor="filter-q" className={LABEL_CLASS}>
              Cari judul artikel
            </label>
            <input
              id="filter-q"
              name="q"
              type="search"
              defaultValue={filters.q}
              placeholder="Kata kunci judul"
              className={INPUT_CLASS}
            />
          </div>

          <div>
            <label htmlFor="filter-kategori" className={LABEL_CLASS}>
              Kategori
            </label>
            <select
              id="filter-kategori"
              name="kategori"
              defaultValue={filters.category}
              className={INPUT_CLASS}
            >
              <option value="">Semua kategori</option>
              {categories.map((category) => (
                <option key={category} value={category}>
                  {category}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-sumber" className={LABEL_CLASS}>
              Sumber
            </label>
            <select
              id="filter-sumber"
              name="sumber"
              defaultValue={filters.source}
              className={INPUT_CLASS}
            >
              <option value="">Semua sumber</option>
              {sources.map((source) => (
                <option key={source.id} value={source.id}>
                  {source.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-mode" className={LABEL_CLASS}>
              Mode produksi
            </label>
            <select id="filter-mode" name="mode" defaultValue={filters.mode} className={INPUT_CLASS}>
              <option value="">Semua mode</option>
              <option value="auto">{PRODUCTION_MODE_LABEL.auto}</option>
              <option value="manual_clips">{PRODUCTION_MODE_LABEL.manual_clips}</option>
            </select>
          </div>

          <div>
            <label htmlFor="filter-qc" className={LABEL_CLASS}>
              Status QC
            </label>
            <select id="filter-qc" name="qc" defaultValue={filters.qc} className={INPUT_CLASS}>
              <option value="">Semua status</option>
              <option value="passed">Lolos QC</option>
              <option value="failed">QC gagal</option>
              <option value="pending">Menunggu QC</option>
            </select>
          </div>

          <div>
            <label htmlFor="filter-retensi" className={LABEL_CLASS}>
              Retensi file
            </label>
            <select
              id="filter-retensi"
              name="retensi"
              defaultValue={filters.retention}
              className={INPUT_CLASS}
            >
              <option value="">Semua retensi</option>
              <option value="tersedia">Masih tersedia</option>
              <option value="terhapus">Dihapus retensi</option>
            </select>
          </div>

          <div>
            <label htmlFor="filter-urut" className={LABEL_CLASS}>
              Urutkan
            </label>
            <select id="filter-urut" name="urut" defaultValue={filters.sort} className={INPUT_CLASS}>
              {VIDEO_SORT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button type="submit" className={BUTTON_CLASS}>
            Terapkan saringan
          </button>
          {filtered ? (
            <Link href="/video" className={QUIET_LINK_CLASS}>
              Reset saringan
            </Link>
          ) : null}
        </div>
      </form>

      <p className="mt-4 text-sm text-muted" aria-live="polite">
        Menampilkan {formatCount(totalInView)} dari {formatCount(totalAll)} video.
        {filtered ? " Saringan aktif." : ""}
      </p>

      {totalAll === 0 ? (
        <div className="mt-4">
          <EmptyBlock title="Belum ada video yang selesai dirender.">
            Video muncul di library setelah worker menyelesaikan render dan QC untuk job berstatus
            disetujui. Buka{" "}
            <Link
              href="/antrean"
              className="motion-safe-color font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink"
            >
              Antrean produksi
            </Link>{" "}
            untuk memeriksa job yang sedang berjalan.
          </EmptyBlock>
        </div>
      ) : videos.length === 0 ? (
        <div className="mt-4">
          <EmptyBlock title="Tidak ada video yang cocok dengan saringan.">
            Ubah kata kunci atau pilih kategori, sumber, mode, atau status lain.
            <div className="mt-2">
              <Link href="/video" className={QUIET_LINK_CLASS}>
                Reset saringan
              </Link>
            </div>
          </EmptyBlock>
        </div>
      ) : (
        <ul className="mt-2">
          {videos.map((video) => (
            <VideoRow key={video.id} video={video} />
          ))}
        </ul>
      )}
    </>
  );
}
