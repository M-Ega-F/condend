import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { notFound } from "next/navigation";

import { LogList } from "@/components/log-list";
import { ErrorState, SectionHeader } from "@/components/page-states";
import { JobStatusTag, QcStatusTag, Tag, VideoAvailabilityTag } from "@/components/tags";
import { requireAdmin } from "@/lib/auth";
import {
  formatDateTime,
  formatDuration,
  formatFileSize,
  shortId,
} from "@/lib/format";
import {
  MEDIA_ASSET_TYPE_LABEL,
  PRODUCTION_MODE_LABEL,
  SCRIPT_STATUS_META,
  VISUAL_TYPE_LABEL,
  type Tone,
} from "@/lib/labels";
import {
  getJobAssets,
  getJobDetail,
  getJobLogs,
  getRetentionDays,
  getScenes,
  getScripts,
  getVideoDetail,
} from "@/lib/queries";
import type { JobStatus, QcDetails } from "@/lib/types";

import { deleteVideoFileAction, regenerateVideoAction } from "../../actions";

export const metadata: Metadata = { title: "Detail video" };

const REGENERATE_JOB_STATUSES: readonly JobStatus[] = ["completed", "failed", "cancelled"];

const BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-accent bg-accent px-4 py-2 text-sm font-semibold text-accent-ink hover:border-accent-strong hover:bg-accent-strong active:border-ink active:bg-ink active:text-paper";
const QUIET_BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent";
const TEXT_LINK_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center text-sm font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent";

function formatSeconds(value: number | string | null | undefined): string {
  if (value === null || value === undefined) {
    return "belum ada";
  }
  const numeric = Number(value);
  if (!Number.isFinite(numeric) || numeric <= 0) {
    return "belum ada";
  }
  return `${numeric.toFixed(1)} detik`;
}

function formatTimestamp(value: number | string | null | undefined): string {
  if (value === null || value === undefined) {
    return "belum ada";
  }
  const numeric = Number(value);
  if (!Number.isFinite(numeric) || numeric < 0) {
    return "belum ada";
  }
  return `${numeric.toFixed(2)} dtk`;
}

function describeQcTone(passed: boolean): Tone {
  return passed ? "done" : "danger";
}

function QcChecks({ details }: { details: QcDetails }) {
  const checks = details.checks ?? [];
  if (checks.length === 0) {
    return (
      <p className="mt-3 text-sm text-muted">
        Belum ada rincian pemeriksaan QC untuk video ini.
      </p>
    );
  }
  return (
    <ul className="mt-2 divide-y divide-rule text-sm">
      {checks.map((check) => (
        <li key={check.id} className="py-2.5">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Tag label={check.passed ? "Lolos" : "Gagal"} tone={describeQcTone(check.passed)} />
            <span className="font-medium text-ink">{check.label ?? check.id}</span>
            <span className="font-mono text-xs text-muted">{check.id}</span>
          </div>
          {check.detail ? (
            <p className="mt-1 break-words text-muted">{check.detail}</p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

export default async function VideoDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { supabase } = await requireAdmin();
  const videoResult = await getVideoDetail(supabase, id);

  if (!videoResult.ok) {
    return (
      <ErrorState
        title="Detail video gagal dimuat"
        message={videoResult.message}
        hint="Pastikan migrasi Fase 4 sudah diterapkan dan koneksi database berjalan."
        retryHref={`/video/${id}`}
      />
    );
  }
  const video = videoResult.data;
  if (!video) {
    notFound();
  }

  const [jobResult, scriptsResult, scenesResult, assetsResult, logsResult, retentionDays] =
    await Promise.all([
      getJobDetail(supabase, video.job_id),
      getScripts(supabase, video.article_id),
      getScenes(supabase, video.job_id),
      getJobAssets(supabase, video.job_id),
      getJobLogs(supabase, video.job_id, 100),
      getRetentionDays(supabase),
    ]);
  const loadError = [jobResult, scriptsResult, scenesResult, assetsResult, logsResult].find(
    (result) => !result.ok,
  );
  if (loadError && !loadError.ok) {
    return (
      <ErrorState
        title="Detail video gagal dimuat"
        message={loadError.message}
        hint="Pastikan migrasi Fase 4 sudah diterapkan."
        retryHref={`/video/${id}`}
      />
    );
  }

  const job = jobResult.ok ? jobResult.data : null;
  const scripts = scriptsResult.ok ? scriptsResult.data : [];
  const scenes = scenesResult.ok ? scenesResult.data : [];
  const assets = assetsResult.ok ? assetsResult.data : [];
  const logs = logsResult.ok ? logsResult.data : [];
  const latestScript = scripts[0] ?? null;
  const title = video.articleTitle ?? "(Artikel tidak ditemukan)";
  const available = !video.deleted_at;
  const hasFile = available && Boolean(video.storage_key);
  const canRegenerate =
    job !== null &&
    REGENERATE_JOB_STATUSES.includes(job.status) &&
    latestScript?.status === "approved";

  return (
    <>
      <Link
        href="/video"
        className="motion-safe-color inline-flex min-h-11 items-center text-sm font-medium text-muted underline decoration-rule-strong underline-offset-4 hover:text-ink hover:decoration-ink"
      >
        Kembali ke library video
      </Link>

      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1">
        <QcStatusTag status={video.qc_status} />
        <VideoAvailabilityTag video={video} />
        {video.productionMode ? (
          <span className="text-xs text-muted">
            {PRODUCTION_MODE_LABEL[video.productionMode] ?? video.productionMode}
          </span>
        ) : null}
        {job ? <JobStatusTag status={job.status} /> : null}
        <span className="text-xs text-muted">
          Video <span className="font-mono text-ink">{shortId(video.id)}</span>
        </span>
      </div>
      <h1 className="mt-2 max-w-3xl font-serif text-3xl leading-tight font-medium text-ink sm:text-4xl">
        {title}
      </h1>
      <p className="mt-1 text-sm text-muted">
        {video.sourceName ?? "sumber tidak diketahui"}
        {video.sourceCategory ? ` · ${video.sourceCategory}` : ""} · dibuat{" "}
        {formatDateTime(video.created_at)}
      </p>
      <div className="mt-1 flex flex-wrap items-center gap-x-4">
        {video.articleUrl ? (
          <a
            href={video.articleUrl}
            target="_blank"
            rel="noreferrer"
            className="motion-safe-color inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4 hover:text-ink"
          >
            Buka artikel sumber
          </a>
        ) : null}
        <Link href={`/antrean/${video.job_id}`} className={TEXT_LINK_CLASS}>
          Buka job produksi
        </Link>
      </div>

      {video.qc_status === "failed" ? (
        <p className="mt-3 max-w-3xl border-l-2 border-accent pl-3 text-sm break-words text-accent">
          <span className="font-medium">QC gagal:</span>{" "}
          {video.qc_details.summary ??
            video.qc_details.failed_checks?.join(", ") ??
            "periksa rincian pemeriksaan di bawah."}
        </p>
      ) : null}

      <div className="mt-8 grid gap-10 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] lg:gap-12">
        <div>
          {hasFile ? (
            <video
              controls
              playsInline
              preload="metadata"
              poster={
                video.thumbnail_key ? `/api/videos/${video.id}/thumbnail` : undefined
              }
              className="aspect-[9/16] w-full rounded-[3px] border border-rule bg-ink object-contain"
            >
              <source src={`/api/videos/${video.id}/file`} type="video/mp4" />
              <span className="text-muted">Browser Anda tidak dapat memutar video MP4 ini.</span>
            </video>
          ) : (
            <div className="flex aspect-[9/16] w-full flex-col items-center justify-center gap-3 rounded-[3px] border border-rule bg-surface p-6 text-center">
              {video.thumbnail_key ? (
                <Image
                  src={`/api/videos/${video.id}/thumbnail`}
                  alt=""
                  width={216}
                  height={384}
                  unoptimized
                  className="w-28 rounded-[3px] border border-rule object-cover"
                />
              ) : null}
              <p className="font-medium text-ink">
                {video.deleted_at
                  ? "File video sudah dihapus oleh retensi."
                  : "File video belum tersedia."}
              </p>
              <p className="text-sm text-muted">
                {video.deleted_at
                  ? "Thumbnail, metadata, script, storyboard, dan log tetap tersimpan di library."
                  : "Render atau QC belum menghasilkan file final. Periksa log job lalu produksi ulang."}
              </p>
            </div>
          )}

          <div className="mt-4 flex flex-wrap items-center gap-3">
            {hasFile ? (
              <>
                <a
                  href={`/api/videos/${video.id}/file`}
                  target="_blank"
                  rel="noreferrer"
                  className={QUIET_BUTTON_CLASS}
                >
                  Tonton di tab baru
                </a>
                <a href={`/api/videos/${video.id}/file?download=1`} className={BUTTON_CLASS}>
                  Unduh MP4
                </a>
                {video.subtitle_key ? (
                  <a
                    href={`/api/videos/${video.id}/subtitle?download=1`}
                    className={QUIET_BUTTON_CLASS}
                  >
                    Unduh SRT
                  </a>
                ) : null}
              </>
            ) : null}
            {video.thumbnail_key && !hasFile ? (
              <a
                href={`/api/videos/${video.id}/thumbnail`}
                target="_blank"
                rel="noreferrer"
                className={QUIET_BUTTON_CLASS}
              >
                Buka thumbnail
              </a>
            ) : null}
            {hasFile ? (
              <details className="min-w-0">
                <summary className={QUIET_BUTTON_CLASS}>Hapus file sekarang</summary>
                <form action={deleteVideoFileAction} className="mt-2 max-w-sm">
                  <input type="hidden" name="video_id" value={video.id} />
                  <p className="text-sm leading-relaxed text-muted">
                    File MP4 dan SRT dihapus permanen dari penyimpanan. Thumbnail, metadata, dan
                    log tetap tersimpan. Tindakan ini tidak bisa dibatalkan.
                  </p>
                  <button
                    type="submit"
                    className={`${QUIET_BUTTON_CLASS} mt-2 border-accent text-accent`}
                  >
                    Konfirmasi hapus file
                  </button>
                </form>
              </details>
            ) : null}
          </div>

          <p className="mt-3 text-sm leading-relaxed text-muted">
            {video.deleted_at
              ? `File video dihapus oleh kebijakan retensi pada ${formatDateTime(video.deleted_at)}.`
              : `File MP4 dan SRT disimpan di R2 serta dihapus otomatis setelah ${retentionDays} hari atau setelah publish. Thumbnail, metadata, script, dan storyboard tetap disimpan.`}
          </p>
        </div>

        <div className="min-w-0">
          <SectionHeader id="spesifikasi-video" title="Spesifikasi dan retensi" />
          <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
            <div>
              <dt className="text-sm text-muted">Durasi</dt>
              <dd className="mt-0.5 tabular-nums text-ink">
                {formatDuration(video.duration_seconds)}
                {video.duration_seconds !== null ? (
                  <span className="text-sm text-muted">
                    {" "}
                    ({Number(video.duration_seconds).toFixed(1)} dtk)
                  </span>
                ) : null}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-muted">Resolusi</dt>
              <dd className="mt-0.5 tabular-nums text-ink">
                {video.width && video.height ? `${video.width} × ${video.height}` : "belum ada"}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-muted">Frame rate</dt>
              <dd className="mt-0.5 tabular-nums text-ink">
                {video.fps ? `${video.fps} fps` : "belum ada"}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-muted">Ukuran file</dt>
              <dd className="mt-0.5 tabular-nums text-ink">
                {formatFileSize(video.file_size_bytes)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-muted">Job</dt>
              <dd className="mt-0.5">
                <Link href={`/antrean/${video.job_id}`} className={TEXT_LINK_CLASS}>
                  <span className="font-mono text-xs">{shortId(video.job_id)}</span>
                </Link>
              </dd>
            </div>
            <div>
              <dt className="text-sm text-muted">Retensi</dt>
              <dd className="mt-0.5 text-ink">
                {available ? `Tersedia · batas ${retentionDays} hari` : "Dihapus retensi"}
              </dd>
            </div>
          </dl>

          <section aria-labelledby="qc-video" className="mt-10">
            <SectionHeader id="qc-video" title="Pemeriksaan kualitas" />
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
              <QcStatusTag status={video.qc_status} />
              {video.qc_details.checked_at ? (
                <span className="text-muted">
                  Dicek {formatDateTime(video.qc_details.checked_at)}
                </span>
              ) : null}
              {video.qc_details.scene_count !== undefined ? (
                <span className="text-muted">{video.qc_details.scene_count} scene</span>
              ) : null}
              {video.qc_details.cue_count !== undefined ? (
                <span className="text-muted">{video.qc_details.cue_count} cue subtitle</span>
              ) : null}
              {video.qc_details.timeline_duration_seconds !== undefined &&
              video.qc_details.timeline_duration_seconds !== null ? (
                <span className="text-muted">
                  timeline {formatSeconds(video.qc_details.timeline_duration_seconds)}
                </span>
              ) : null}
            </div>
            {video.qc_details.summary ? (
              <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink">
                {video.qc_details.summary}
              </p>
            ) : null}
            <QcChecks details={video.qc_details} />

            <div className="mt-6 border-t border-rule pt-4">
              <h3 className="text-sm font-semibold text-ink">Produksi ulang</h3>
              {canRegenerate ? (
                <>
                  <p className="mt-1 max-w-xl text-sm text-muted">
                    Buat ulang aset visual, suara, subtitle, musik, dan render memakai script serta
                    storyboard yang sudah disetujui.
                  </p>
                  <form action={regenerateVideoAction} className="mt-3">
                    <input type="hidden" name="video_id" value={video.id} />
                    <input type="hidden" name="job_id" value={video.job_id} />
                    <button type="submit" className={BUTTON_CLASS}>
                      Produksi ulang video
                    </button>
                  </form>
                </>
              ) : (
                <p className="mt-1 max-w-xl text-sm text-muted">
                  Video bisa diproduksi ulang setelah job selesai, gagal, atau dibatalkan dan
                  script berstatus disetujui.
                </p>
              )}
            </div>
          </section>
        </div>
      </div>

      <section aria-labelledby="script-video" className="mt-12">
        <SectionHeader id="script-video" title="Script" />
        {latestScript ? (
          <article className="mt-3 max-w-3xl">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <p className="font-serif text-xl font-medium text-ink">
                Versi {latestScript.version}
              </p>
              <Tag
                label={SCRIPT_STATUS_META[latestScript.status].label}
                tone={SCRIPT_STATUS_META[latestScript.status].tone}
              />
              <span className="text-xs text-muted">
                {latestScript.word_count ?? "?"} kata · perkiraan{" "}
                {latestScript.estimated_duration_seconds ?? "?"} detik ·{" "}
                {formatDateTime(latestScript.created_at)}
              </span>
            </div>
            <dl className="mt-3 space-y-2 text-sm leading-relaxed">
              <div>
                <dt className="font-medium text-ink">Hook</dt>
                <dd className="text-ink">{latestScript.hook}</dd>
              </div>
              {latestScript.context ? (
                <div>
                  <dt className="font-medium text-ink">Konteks</dt>
                  <dd className="text-ink">{latestScript.context}</dd>
                </div>
              ) : null}
              {latestScript.main_story ? (
                <div>
                  <dt className="font-medium text-ink">Cerita utama</dt>
                  <dd className="text-ink">{latestScript.main_story}</dd>
                </div>
              ) : null}
              {latestScript.supporting_facts.length > 0 ? (
                <div>
                  <dt className="font-medium text-ink">Fakta pendukung</dt>
                  <dd>
                    <ul className="list-disc space-y-1 pl-5 text-ink">
                      {latestScript.supporting_facts.map((fact) => (
                        <li key={fact}>{fact}</li>
                      ))}
                    </ul>
                  </dd>
                </div>
              ) : null}
              {latestScript.closing ? (
                <div>
                  <dt className="font-medium text-ink">Penutup</dt>
                  <dd className="text-ink">{latestScript.closing}</dd>
                </div>
              ) : null}
            </dl>
            <details className="mt-2 text-sm">
              <summary className="inline-flex min-h-11 cursor-pointer items-center text-muted underline underline-offset-4 hover:text-ink">
                Teks lengkap script
              </summary>
              <p className="mt-1 leading-relaxed text-ink">{latestScript.full_text}</p>
            </details>
          </article>
        ) : (
          <p className="mt-3 text-sm text-muted">Belum ada script untuk artikel video ini.</p>
        )}
      </section>

      <section aria-labelledby="storyboard-video" className="mt-10">
        <SectionHeader id="storyboard-video" title="Storyboard dan prompt pack" />
        {scenes.length === 0 ? (
          <p className="mt-3 text-sm text-muted">Belum ada scene untuk video ini.</p>
        ) : (
          <ol className="mt-2">
            {scenes.map((scene) => (
              <li key={scene.id} className="border-b border-rule py-5">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                  <p className="font-serif text-xl font-medium text-ink">
                    Scene {scene.scene_order}
                  </p>
                  <span className="text-xs text-muted">
                    mulai {formatTimestamp(scene.start_seconds)} · durasi{" "}
                    {Number(scene.duration_seconds).toFixed(1)} detik ·{" "}
                    {VISUAL_TYPE_LABEL[scene.visual_type] ?? scene.visual_type} ·{" "}
                    {scene.motion_preset ?? "tanpa gerak"} · {scene.transition ?? "cut"} · status{" "}
                    <span className="font-mono text-ink">{scene.generation_status}</span>
                  </span>
                </div>
                {scene.generation_error ? (
                  <p className="mt-2 max-w-3xl border-l-2 border-accent pl-3 text-sm break-words text-accent">
                    Galat aset: {scene.generation_error}
                  </p>
                ) : null}
                <dl className="mt-2 max-w-3xl space-y-1 text-sm leading-relaxed">
                  <div>
                    <dt className="font-medium text-ink">Narasi</dt>
                    <dd className="text-ink">{scene.narration}</dd>
                  </div>
                  <div>
                    <dt className="font-medium text-ink">Subtitle</dt>
                    <dd className="text-ink">{scene.subtitle_text}</dd>
                  </div>
                  <div>
                    <dt className="font-medium text-ink">Prompt visual</dt>
                    <dd className="text-ink">{scene.visual_prompt}</dd>
                  </div>
                  <div>
                    <dt className="font-medium text-ink">Negative prompt</dt>
                    <dd className="text-muted">{scene.negative_prompt}</dd>
                  </div>
                  {scene.prompt_pack && Object.keys(scene.prompt_pack).length > 0 ? (
                    <div>
                      <dt className="font-medium text-ink">Prompt pack</dt>
                      <dd className="text-muted">
                        <pre className="mt-1 overflow-x-auto text-xs">
                          {JSON.stringify(scene.prompt_pack, null, 2)}
                        </pre>
                      </dd>
                    </div>
                  ) : null}
                </dl>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section aria-labelledby="aset-media" className="mt-10">
        <SectionHeader id="aset-media" title="Aset media" />
        {assets.length === 0 ? (
          <p className="mt-3 text-sm text-muted">
            Aset media belum tercatat atau sudah dihapus. Produksi ulang video untuk membuat aset
            baru.
          </p>
        ) : (
          <ul className="mt-2 divide-y divide-rule">
            {assets.map((asset) => (
              <li key={asset.id} className="py-4">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                  <span className="font-medium text-ink">
                    {MEDIA_ASSET_TYPE_LABEL[asset.type] ?? asset.type}
                  </span>
                  <span className="text-sm text-muted">
                    {asset.provider ?? "internal"} · {asset.source} · status{" "}
                    <span className="font-mono text-ink">{asset.status}</span>
                  </span>
                </div>
                <p className="mt-1 text-sm text-muted">
                  {asset.mime_type}
                  {asset.width && asset.height ? ` · ${asset.width} × ${asset.height}` : ""}
                  {asset.duration_seconds
                    ? ` · ${Number(asset.duration_seconds).toFixed(1)} detik`
                    : ""}
                  {asset.size_bytes ? ` · ${formatFileSize(asset.size_bytes)}` : ""}
                  {asset.scene_id ? ` · scene ${shortId(asset.scene_id)}` : ""}
                </p>
                <details className="mt-1 text-sm">
                  <summary className="inline-flex min-h-11 cursor-pointer items-center text-muted underline underline-offset-4 hover:text-ink">
                    Lisensi dan metadata
                  </summary>
                  <dl className="mt-1 max-w-3xl space-y-2 text-xs">
                    <div>
                      <dt className="font-medium text-ink">Lisensi</dt>
                      <dd>
                        <pre className="overflow-x-auto text-muted">
                          {JSON.stringify(asset.license_info, null, 2)}
                        </pre>
                      </dd>
                    </div>
                    <div>
                      <dt className="font-medium text-ink">Metadata</dt>
                      <dd>
                        <pre className="overflow-x-auto text-muted">
                          {JSON.stringify(asset.metadata, null, 2)}
                        </pre>
                      </dd>
                    </div>
                  </dl>
                </details>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="log-video" className="mt-10">
        <SectionHeader id="log-video" title="Log pipeline" />
        {logs.length === 0 ? (
          <p className="mt-3 text-sm text-muted">Belum ada log untuk job video ini.</p>
        ) : (
          <div className="mt-3">
            <LogList logs={logs} />
          </div>
        )}
      </section>
    </>
  );
}
