import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ErrorState, SectionHeader } from "@/components/page-states";
import { ProgressBar } from "@/components/progress-bar";
import { JobStatusTag, Tag } from "@/components/tags";
import { requireAdmin } from "@/lib/auth";
import { formatDateTime, shortId } from "@/lib/format";
import {
  ELIGIBILITY_STATUS_META,
  PRODUCTION_MODE_LABEL,
  SCRIPT_STATUS_META,
  VISUAL_TYPE_LABEL,
} from "@/lib/labels";
import { getArticleAnalysis, getJobDetail, getScenes, getScripts } from "@/lib/queries";

import { approveContentAction, regenerateStoryboardAction, rejectScriptAction } from "../../actions";

export const metadata: Metadata = { title: "Detail job" };

const BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-accent bg-accent px-4 py-2 text-sm font-semibold text-accent-ink hover:border-accent-strong hover:bg-accent-strong active:border-ink active:bg-ink active:text-paper";
const QUIET_BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent";

function score(value: number | null): string {
  return value === null ? "belum ada" : value.toFixed(0);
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

  const [analysisResult, scriptsResult, scenesResult] = await Promise.all([
    getArticleAnalysis(supabase, job.article_id),
    getScripts(supabase, job.article_id),
    getScenes(supabase, job.id),
  ]);
  const loadError = [analysisResult, scriptsResult, scenesResult].find(
    (result) => !result.ok,
  );
  if (loadError && !loadError.ok) {
    return (
      <ErrorState
        title="Detail konten gagal dimuat"
        message={loadError.message}
        hint="Pastikan migrasi Fase 3 sudah diterapkan."
        retryHref={`/antrean/${id}`}
      />
    );
  }
  const analysis = analysisResult.ok ? analysisResult.data : null;
  const scripts = scriptsResult.ok ? scriptsResult.data : [];
  const scenes = scenesResult.ok ? scenesResult.data : [];
  const latestScript = scripts[0] ?? null;
  const awaitingReview = job.status === "awaiting_review";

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
                    {Number(scene.duration_seconds).toFixed(1)} detik ·{" "}
                    {VISUAL_TYPE_LABEL[scene.visual_type] ?? scene.visual_type} ·{" "}
                    {scene.motion_preset ?? "tanpa gerak"} · {scene.transition ?? "cut"}
                  </span>
                </div>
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
    </>
  );
}
