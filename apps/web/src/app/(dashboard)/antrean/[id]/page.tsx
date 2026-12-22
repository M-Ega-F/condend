import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { notFound } from "next/navigation";

import { CopyButton } from "@/components/copy-button";
import { LogList } from "@/components/log-list";
import { ManualClipUpload, type UploadScene } from "@/components/manual-clip-upload";
import { ErrorState, SectionHeader } from "@/components/page-states";
import { ProgressBar } from "@/components/progress-bar";
import {
  JobStatusTag,
  ManualAssetStatusTag,
  QcStatusTag,
  Tag,
  VideoAvailabilityTag,
} from "@/components/tags";
import { requireAdmin } from "@/lib/auth";
import {
  formatDateTime,
  formatDuration,
  formatFileSize,
  shortId,
} from "@/lib/format";
import {
  ELIGIBILITY_STATUS_META,
  MEDIA_ASSET_TYPE_LABEL,
  PRODUCTION_MODE_LABEL,
  SCRIPT_STATUS_META,
  VISUAL_TYPE_LABEL,
} from "@/lib/labels";
import { getManualClipSettings } from "@/lib/manual-clips";
import {
  getArticleAnalysis,
  getGeneratedVideoForJob,
  getJobAssets,
  getJobDetail,
  getJobLogs,
  getScenes,
  getScripts,
} from "@/lib/queries";
import type { JobStatus, SceneRow } from "@/lib/types";

import {
  approveContentAction,
  finalizeManualUploadAction,
  regenerateStoryboardAction,
  regenerateVideoAction,
  rejectScriptAction,
} from "../../actions";

export const metadata: Metadata = { title: "Detail job" };

const REGENERATE_JOB_STATUSES: readonly JobStatus[] = ["completed", "failed", "cancelled"];

const BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-accent bg-accent px-4 py-2 text-sm font-semibold text-accent-ink hover:border-accent-strong hover:bg-accent-strong active:border-ink active:bg-ink active:text-paper";
const QUIET_BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent";
const TEXT_LINK_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center text-sm font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent";

function score(value: number | null): string {
  return value === null ? "belum ada" : value.toFixed(0);
}

function promptPackText(scene: SceneRow): string {
  const pack = (scene.prompt_pack ?? {}) as Record<string, unknown>;
  return [
    `Scene ${scene.scene_order} | durasi target ${Number(scene.duration_seconds).toFixed(1)} detik`,
    `Prompt: ${String(pack.prompt ?? scene.visual_prompt ?? "")}`,
    `Negative prompt: ${String(pack.negative_prompt ?? scene.negative_prompt ?? "")}`,
    `Spesifikasi: ${String(pack.aspect_ratio ?? "9:16")} ${String(pack.resolution ?? "1080x1920")} @ ${String(pack.fps ?? 30)} fps`,
    `Arahan kamera: ${String(pack.camera_direction ?? scene.motion_preset ?? "-")}`,
    `Kebutuhan aset: ${String(pack.asset_requirements ?? scene.asset_requirements ?? "-")}`,
    "Tanpa teks, watermark, logo, atau narasi di dalam klip.",
  ].join("\n");
}

export default async function JobDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { supabase } = await requireAdmin();
  const jobResult = await getJobDetail(supabase, id);

  if (!jobResult.ok) {
    return (
      <ErrorState
        title="Job gagal dimuat"
        message={jobResult.message}
        hint="Pastikan migrasi Supabase sudah diterapkan dan koneksi database berjalan."
        retryHref={`/antrean/${id}`}
      />
    );
  }
  const job = jobResult.data;
  if (!job) {
    notFound();
  }

  const [
    analysisResult,
    scriptsResult,
    scenesResult,
    videoResult,
    assetsResult,
    logsResult,
  ] = await Promise.all([
    getArticleAnalysis(supabase, job.article_id),
    getScripts(supabase, job.article_id),
    getScenes(supabase, job.id),
    getGeneratedVideoForJob(supabase, job.id),
    getJobAssets(supabase, job.id),
    getJobLogs(supabase, job.id, 100),
  ]);
  const loadError = [
    analysisResult,
    scriptsResult,
    scenesResult,
    videoResult,
    assetsResult,
    logsResult,
  ].find((result) => !result.ok);
  if (loadError && !loadError.ok) {
    return (
      <ErrorState
        title="Detail konten gagal dimuat"
        message={loadError.message}
        hint="Pastikan migrasi Fase 4 sudah diterapkan."
        retryHref={`/antrean/${id}`}
      />
    );
  }
  const analysis = analysisResult.ok ? analysisResult.data : null;
  const scripts = scriptsResult.ok ? scriptsResult.data : [];
  const scenes = scenesResult.ok ? scenesResult.data : [];
  const generatedVideo = videoResult.ok ? videoResult.data : null;
  const assets = assetsResult.ok ? assetsResult.data : [];
  const logs = logsResult.ok ? logsResult.data : [];
  const latestScript = scripts[0] ?? null;
  const awaitingReview = job.status === "awaiting_review";
  const canRegenerate =
    REGENERATE_JOB_STATUSES.includes(job.status) && latestScript?.status === "approved";
  const isManual = job.production_mode === "manual_clips";
  const manualSettings = isManual ? await getManualClipSettings(supabase) : null;
  const assetBySceneId = new Map(
    assets
      .filter((asset): asset is typeof asset & { scene_id: string } => asset.scene_id !== null)
      .map((asset) => [asset.scene_id, asset]),
  );
  const uploadScenes: UploadScene[] = scenes.map((scene) => {
    const asset = assetBySceneId.get(scene.id) ?? null;
    const filename =
      asset && typeof asset.metadata.original_filename === "string"
        ? asset.metadata.original_filename
        : null;
    return {
      id: scene.id,
      scene_order: scene.scene_order,
      duration_seconds: Number(scene.duration_seconds),
      manual_asset_status: scene.manual_asset_status,
      manual_asset_error: scene.manual_asset_error,
      uploaded_filename: filename,
    };
  });

  return (
    <>
      <Link
        href="/antrean"
        className="motion-safe-color inline-flex min-h-11 items-center text-sm font-medium text-muted underline decoration-rule-strong underline-offset-4 hover:text-ink hover:decoration-ink"
      >
        Kembali ke antrean
      </Link>

      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
        <JobStatusTag status={job.status} />
        <span className="text-xs text-muted">
          Job <span className="font-mono text-ink">{shortId(job.id)}</span>
        </span>
        <span className="text-xs text-muted">
          {PRODUCTION_MODE_LABEL[job.production_mode] ?? job.production_mode}
        </span>
      </div>
      <h1 className="mt-2 max-w-3xl font-serif text-3xl leading-tight font-medium text-ink sm:text-4xl">
        {job.articleTitle ?? "Artikel tidak ditemukan"}
      </h1>
      <p className="mt-1 text-sm text-muted">
        Tahap <span className="font-mono text-xs text-ink">{job.current_stage}</span> · diperbarui{" "}
        {formatDateTime(job.updated_at)}
      </p>
      {job.articleUrl ? (
        <a
          href={job.articleUrl}
          target="_blank"
          rel="noreferrer"
          className="motion-safe-color mt-2 inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4 hover:text-ink"
        >
          Buka artikel sumber
        </a>
      ) : null}

      <div className="mt-4 max-w-md">
        <ProgressBar value={job.progress} label="Kemajuan job" />
      </div>
      {job.last_error ? (
        <p className="mt-3 max-w-3xl border-l-2 border-accent pl-3 text-sm break-words text-accent">
          <span className="font-medium">Galat terakhir:</span> {job.last_error}
        </p>
      ) : null}

      {generatedVideo ? (
        <section aria-labelledby="video-hasil" className="mt-8">
          <SectionHeader
            id="video-hasil"
            title="Video hasil"
            action={
              <Link href={`/video/${generatedVideo.id}`} className={TEXT_LINK_CLASS}>
                Buka di library video
              </Link>
            }
          />
          <div className="mt-4 grid gap-4 sm:grid-cols-[6.5rem_minmax(0,1fr)] sm:gap-6">
            <div className="w-24 sm:w-full">
              {generatedVideo.thumbnail_key ? (
                <Image
                  src={`/api/videos/${generatedVideo.id}/thumbnail`}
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
                <QcStatusTag status={generatedVideo.qc_status} />
                <VideoAvailabilityTag video={generatedVideo} />
                <span className="text-xs text-muted">
                  {formatDuration(generatedVideo.duration_seconds)}
                  {generatedVideo.width && generatedVideo.height
                    ? ` · ${generatedVideo.width} × ${generatedVideo.height}`
                    : ""}
                  {" · "}
                  {formatFileSize(generatedVideo.file_size_bytes)}
                </span>
              </div>
              {generatedVideo.qc_status === "failed" ? (
                <p className="mt-2 max-w-2xl border-l-2 border-accent pl-3 text-sm break-words text-accent">
                  <span className="font-medium">QC gagal:</span>{" "}
                  {generatedVideo.qc_details.summary ??
                    generatedVideo.qc_details.failed_checks?.join(", ") ??
                    "periksa detail QC di halaman video."}
                </p>
              ) : null}
              <p className="mt-2 text-sm text-muted">
                Dibuat {formatDateTime(generatedVideo.created_at)}
                {generatedVideo.deleted_at
                  ? ` · file dihapus retensi ${formatDateTime(generatedVideo.deleted_at)}`
                  : ""}
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2">
                <Link href={`/video/${generatedVideo.id}`} className={TEXT_LINK_CLASS}>
                  Detail video dan QC
                </Link>
                {!generatedVideo.deleted_at && generatedVideo.storage_key ? (
                  <>
                    <a
                      href={`/api/videos/${generatedVideo.id}/file`}
                      target="_blank"
                      rel="noreferrer"
                      className={TEXT_LINK_CLASS}
                    >
                      Tonton video
                    </a>
                    <a
                      href={`/api/videos/${generatedVideo.id}/file?download=1`}
                      className={TEXT_LINK_CLASS}
                    >
                      Unduh MP4
                    </a>
                  </>
                ) : null}
              </div>
            </div>
          </div>
        </section>
      ) : null}

      {REGENERATE_JOB_STATUSES.includes(job.status) ? (
        <section aria-labelledby="produksi-ulang" className="mt-8 border-y border-ink py-5">
          <h2 id="produksi-ulang" className="font-serif text-2xl font-medium text-ink">
            Produksi ulang video
          </h2>
          {canRegenerate ? (
            <>
              <p className="mt-1 max-w-2xl text-sm text-muted">
                Jalankan ulang pipeline media dari tahap aset visual memakai script dan storyboard
                yang sudah disetujui. Aset lama dihapus dan job kembali ke antrean produksi.
              </p>
              <form action={regenerateVideoAction} className="mt-3">
                <input type="hidden" name="job_id" value={job.id} />
                <button type="submit" className={QUIET_BUTTON_CLASS}>
                  Produksi ulang video
                </button>
              </form>
            </>
          ) : (
            <p className="mt-1 max-w-2xl text-sm text-muted">
              Produksi ulang video membutuhkan script berstatus disetujui. Setujui script terlebih
              dahulu atau buat ulang konten.
            </p>
          )}
        </section>
      ) : null}

      {awaitingReview && latestScript ? (
        <section aria-labelledby="tindakan-review" className="mt-8 border-y border-ink py-5">
          <h2 id="tindakan-review" className="font-serif text-2xl font-medium text-ink">
            Tindakan review
          </h2>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            Setujui jika script dan storyboard sudah layak, atau minta worker membuat ulang bagian
            yang belum pas.
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <form action={approveContentAction} className="inline-flex">
              <input type="hidden" name="job_id" value={job.id} />
              <input type="hidden" name="script_id" value={latestScript.id} />
              <button type="submit" className={BUTTON_CLASS}>
                Setujui script dan storyboard
              </button>
            </form>
            <form action={rejectScriptAction} className="inline-flex">
              <input type="hidden" name="job_id" value={job.id} />
              <input type="hidden" name="script_id" value={latestScript.id} />
              <button type="submit" className={QUIET_BUTTON_CLASS}>
                Buat ulang script
              </button>
            </form>
            <form action={regenerateStoryboardAction} className="inline-flex">
              <input type="hidden" name="job_id" value={job.id} />
              <button type="submit" className={QUIET_BUTTON_CLASS}>
                Buat ulang storyboard
              </button>
            </form>
          </div>
        </section>
      ) : null}

      {isManual && scenes.length > 0 ? (
        <section aria-labelledby="prompt-pack" className="mt-10">
          <SectionHeader
            id="prompt-pack"
            title="Prompt pack per scene"
            action={
              <a href={`/api/jobs/${job.id}/prompt-pack`} className={TEXT_LINK_CLASS}>
                Unduh prompt pack (JSON)
              </a>
            }
          />
          <p className="mt-2 max-w-2xl text-sm text-muted">
            Buat klip video di tool eksternal (Flow, Veo, Kling, dan sejenisnya) memakai prompt ini,
            lalu unggah hasilnya per scene di bagian unggah. Spesifikasi klip: 9:16 vertikal,
            minimal 1080×1920, 30 fps.
          </p>
          <ol className="mt-2">
            {scenes.map((scene) => (
              <li key={scene.id} className="border-b border-rule py-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-serif text-xl font-medium text-ink">
                    Scene {scene.scene_order}
                  </p>
                  <CopyButton
                    text={promptPackText(scene)}
                    label={`Salin prompt scene ${scene.scene_order}`}
                  />
                </div>
                <dl className="mt-2 max-w-3xl space-y-1 text-sm leading-relaxed">
                  <div>
                    <dt className="font-medium text-ink">Prompt</dt>
                    <dd className="text-ink">{scene.visual_prompt ?? "Belum ada prompt."}</dd>
                  </div>
                  <div>
                    <dt className="font-medium text-ink">Negative prompt</dt>
                    <dd className="text-muted">{scene.negative_prompt ?? "-"}</dd>
                  </div>
                  <div>
                    <dt className="font-medium text-ink">Arahan kamera</dt>
                    <dd className="text-ink">
                      {String(scene.prompt_pack?.camera_direction ?? scene.motion_preset ?? "-")}
                    </dd>
                  </div>
                </dl>
                <details className="mt-1 text-sm">
                  <summary className="inline-flex min-h-11 cursor-pointer items-center text-muted underline underline-offset-4 hover:text-ink">
                    Prompt pack lengkap
                  </summary>
                  <pre className="mt-1 max-w-3xl overflow-x-auto text-xs text-muted">
                    {JSON.stringify(scene.prompt_pack ?? {}, null, 2)}
                  </pre>
                </details>
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      {isManual ? (
        <section aria-labelledby="unggah-klip" className="mt-10">
          <SectionHeader id="unggah-klip" title="Unggah klip manual" />
          <p className="mt-2 max-w-2xl text-sm text-muted">
            Unggah satu klip per scene. Setelah semua scene punya klip, job otomatis diteruskan ke
            perakitan, atau tekan tombol selesaikan upload. Klip divalidasi worker: format,
            resolusi, rasio 9:16, dan durasi minimal 85% durasi scene.
          </p>
          {job.manual_deadline_at ? (
            <p className="mt-1 text-sm text-muted">
              Tenggat unggahan:{" "}
              <span className="text-ink">{formatDateTime(job.manual_deadline_at)}</span>
            </p>
          ) : null}
          {manualSettings ? (
            <ManualClipUpload
              jobId={job.id}
              scenes={uploadScenes}
              allowedExtensions={manualSettings.allowedExtensions}
              maxSizeMb={manualSettings.maxSizeMb}
              disabled={job.status !== "awaiting_manual_assets"}
            />
          ) : null}
          {job.status === "awaiting_manual_assets" ? (
            <form action={finalizeManualUploadAction} className="mt-4">
              <input type="hidden" name="job_id" value={job.id} />
              <button type="submit" className={QUIET_BUTTON_CLASS}>
                Selesaikan upload dan mulai perakitan
              </button>
            </form>
          ) : null}
        </section>
      ) : null}

      <section aria-labelledby="analisis-artikel" className="mt-10">
        <SectionHeader id="analisis-artikel" title="Analisis artikel" />
        {analysis ? (
          <div className="mt-3 max-w-3xl text-sm leading-relaxed">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <Tag
                label={ELIGIBILITY_STATUS_META[analysis.eligibility_status].label}
                tone={ELIGIBILITY_STATUS_META[analysis.eligibility_status].tone}
              />
              <span className="text-muted">
                Kualitas <span className="text-ink">{score(analysis.quality_score)}</span>/100 ·
                Kelayakan <span className="text-ink">{score(analysis.eligibility_score)}</span>/100
              </span>
              <span className="text-muted">
                {analysis.model} · prompt {analysis.prompt_version}
              </span>
            </div>
            {analysis.topic ? <p className="mt-2 font-medium text-ink">{analysis.topic}</p> : null}
            {analysis.summary ? <p className="mt-1 text-ink">{analysis.summary}</p> : null}
            {analysis.story_angle ? (
              <p className="mt-1 text-muted">Sudut cerita: {analysis.story_angle}</p>
            ) : null}
            {analysis.main_facts.length > 0 ? (
              <ul className="mt-2 list-disc space-y-1 pl-5 text-ink">
                {analysis.main_facts.map((fact) => (
                  <li key={fact}>{fact}</li>
                ))}
              </ul>
            ) : null}
            {analysis.rejection_reason ? (
              <p className="mt-2 border-l-2 border-accent pl-3 text-accent">
                {analysis.rejection_reason}
              </p>
            ) : null}
          </div>
        ) : (
          <p className="mt-3 text-sm text-muted">Belum ada analisis untuk artikel ini.</p>
        )}
      </section>

      <section aria-labelledby="script-video" className="mt-10">
        <SectionHeader id="script-video" title="Script" />
        {scripts.length === 0 ? (
          <p className="mt-3 text-sm text-muted">Belum ada script.</p>
        ) : (
          <ol className="mt-2 space-y-6">
            {scripts.map((script) => {
              const meta = SCRIPT_STATUS_META[script.status];
              return (
                <li key={script.id} className="border-b border-rule pb-5">
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                    <p className="font-serif text-xl font-medium text-ink">
                      Versi {script.version}
                    </p>
                    <Tag label={meta.label} tone={meta.tone} />
                    <span className="text-xs text-muted">
                      {script.word_count ?? "?"} kata · target{" "}
                      {script.estimated_duration_seconds ?? "?"} detik ·{" "}
                      {formatDateTime(script.created_at)}
                    </span>
                  </div>
                  <dl className="mt-3 max-w-3xl space-y-2 text-sm leading-relaxed">
                    <div>
                      <dt className="font-medium text-ink">Hook</dt>
                      <dd className="text-ink">{script.hook}</dd>
                    </div>
                    {script.context ? (
                      <div>
                        <dt className="font-medium text-ink">Konteks</dt>
                        <dd className="text-ink">{script.context}</dd>
                      </div>
                    ) : null}
                    {script.main_story ? (
                      <div>
                        <dt className="font-medium text-ink">Cerita utama</dt>
                        <dd className="text-ink">{script.main_story}</dd>
                      </div>
                    ) : null}
                    {script.supporting_facts.length > 0 ? (
                      <div>
                        <dt className="font-medium text-ink">Fakta pendukung</dt>
                        <dd>
                          <ul className="list-disc space-y-1 pl-5 text-ink">
                            {script.supporting_facts.map((fact) => (
                              <li key={fact}>{fact}</li>
                            ))}
                          </ul>
                        </dd>
                      </div>
                    ) : null}
                    {script.closing ? (
                      <div>
                        <dt className="font-medium text-ink">Penutup</dt>
                        <dd className="text-ink">{script.closing}</dd>
                      </div>
                    ) : null}
                  </dl>
                  <details className="mt-2 max-w-3xl text-sm">
                    <summary className="inline-flex min-h-11 cursor-pointer items-center text-muted underline underline-offset-4 hover:text-ink">
                      Teks lengkap
                    </summary>
                    <p className="mt-1 leading-relaxed text-ink">{script.full_text}</p>
                  </details>
                </li>
              );
            })}
          </ol>
        )}
      </section>

      <section aria-labelledby="storyboard-video" className="mt-10">
        <SectionHeader id="storyboard-video" title="Storyboard" />
        {scenes.length === 0 ? (
          <p className="mt-3 text-sm text-muted">Belum ada scene.</p>
        ) : (
          <ol className="mt-2">
            {scenes.map((scene) => (
              <li key={scene.id} className="border-b border-rule py-5">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                  <p className="font-serif text-xl font-medium text-ink">
                    Scene {scene.scene_order}
                  </p>
                  <span className="text-xs text-muted">
                    mulai{" "}
                    {scene.start_seconds !== null && Number(scene.start_seconds) >= 0
                      ? `${Number(scene.start_seconds).toFixed(2)} dtk`
                      : "belum ada"}{" "}
                    · {Number(scene.duration_seconds).toFixed(1)} detik ·{" "}
                    {VISUAL_TYPE_LABEL[scene.visual_type] ?? scene.visual_type} ·{" "}
                    {scene.motion_preset ?? "tanpa gerak"} · {scene.transition ?? "cut"} · status{" "}
                    <span className="font-mono text-ink">{scene.generation_status}</span>
                  </span>
                  {scene.visual_type === "manual_clip" ? (
                    <ManualAssetStatusTag status={scene.manual_asset_status} />
                  ) : null}
                </div>
                {scene.generation_error ? (
                  <p className="mt-2 max-w-3xl border-l-2 border-accent pl-3 text-sm break-words text-accent">
                    Galat aset: {scene.generation_error}
                  </p>
                ) : null}
                {scene.manual_asset_error ? (
                  <p className="mt-2 max-w-3xl border-l-2 border-accent pl-3 text-sm break-words text-accent">
                    Galat klip: {scene.manual_asset_error}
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
          <p className="mt-3 text-sm text-muted">Belum ada aset media untuk job ini.</p>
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
                </p>
                <details className="mt-1 text-sm">
                  <summary className="inline-flex min-h-11 cursor-pointer items-center text-muted underline underline-offset-4 hover:text-ink">
                    Lisensi dan metadata
                  </summary>
                  <pre className="mt-1 max-w-3xl overflow-x-auto text-xs text-muted">
                    {JSON.stringify(
                      { license: asset.license_info, metadata: asset.metadata },
                      null,
                      2,
                    )}
                  </pre>
                </details>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="log-job" className="mt-10">
        <SectionHeader id="log-job" title="Log job" />
        {logs.length === 0 ? (
          <p className="mt-3 text-sm text-muted">Belum ada log untuk job ini.</p>
        ) : (
          <div className="mt-3">
            <LogList logs={logs} />
          </div>
        )}
      </section>
    </>
  );
}
