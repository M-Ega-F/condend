import type { SupabaseClient } from "@supabase/supabase-js";

import {
  ATTENTION_LABELS,
  ATTENTION_STATUSES,
  FINISHED_STATUSES,
  QUEUE_FILTER_STATUSES,
  RUNNING_STATUSES,
  type AttentionStatus,
  type QueueFilter,
} from "./labels";
import type {
  AnalysisRow,
  ArticleRow,
  IngestionRunRow,
  JobDetail,
  JobRow,
  LogRow,
  SceneRow,
  ScriptRow,
  SourceRow,
} from "./types";

export type QueryResult<T> = { ok: true; data: T } | { ok: false; message: string };

export type JobListItem = JobRow & { articleTitle: string | null };

export type OverviewData = {
  counts: {
    activeSources: number;
    articles: number;
    openJobs: number;
    storedVideos: number;
  };
  attention: { status: AttentionStatus; count: number; label: string }[];
  activeJobs: JobListItem[];
  recentLogs: LogRow[];
};

export type QueueCounts = Record<QueueFilter, number>;

const JOB_COLUMNS =
  "id, article_id, production_mode, status, current_stage, progress, priority, retry_count, max_retries, last_error, lease_owner, lease_expires_at, created_at, updated_at, completed_at, articles(title)";
const LOG_COLUMNS = "id, job_id, stage, level, message, provider, created_at";
const CLOSED_JOB_FILTER = "(completed,failed,cancelled)";

function toJobItem(raw: unknown): JobListItem {
  const row = raw as JobRow & { articles?: unknown };
  let articleTitle: string | null = null;
  const article = row.articles;

  if (Array.isArray(article)) {
    const first = article[0] as { title?: unknown } | undefined;
    if (first && typeof first.title === "string") {
      articleTitle = first.title;
    }
  } else if (article && typeof article === "object" && "title" in article) {
    const title = (article as { title?: unknown }).title;
    if (typeof title === "string") {
      articleTitle = title;
    }
  }

  return { ...row, progress: Number(row.progress ?? 0), articleTitle };
}

export async function getOverview(supabase: SupabaseClient): Promise<QueryResult<OverviewData>> {
  const [sourcesRes, articlesRes, openJobsRes, videosRes, attentionRes, activeJobsRes, logsRes] =
    await Promise.all([
      supabase.from("rss_sources").select("id", { count: "exact" }).eq("enabled", true).limit(1),
      supabase.from("articles").select("id", { count: "exact", head: true }),
      supabase
        .from("video_jobs")
        .select("id", { count: "exact", head: true })
        .not("status", "in", CLOSED_JOB_FILTER),
      supabase
        .from("generated_videos")
        .select("id", { count: "exact", head: true })
        .is("deleted_at", null),
      supabase.from("video_jobs").select("status").in("status", [...ATTENTION_STATUSES]),
      supabase
        .from("video_jobs")
        .select(JOB_COLUMNS)
        .not("status", "in", CLOSED_JOB_FILTER)
        .order("updated_at", { ascending: false })
        .limit(5),
      supabase
        .from("workflow_logs")
        .select(LOG_COLUMNS)
        .order("created_at", { ascending: false })
        .limit(6),
    ]);

  const firstError = [
    sourcesRes,
    articlesRes,
    openJobsRes,
    videosRes,
    attentionRes,
    activeJobsRes,
    logsRes,
  ].find((result) => result.error)?.error;
  if (firstError) {
    return { ok: false, message: firstError.message };
  }

  const tally = new Map<string, number>();
  for (const row of (attentionRes.data ?? []) as { status: string }[]) {
    tally.set(row.status, (tally.get(row.status) ?? 0) + 1);
  }

  const attention = ATTENTION_STATUSES.flatMap((status) => {
    const count = tally.get(status) ?? 0;
    return count > 0 ? [{ status, count, label: ATTENTION_LABELS[status] }] : [];
  });

  return {
    ok: true,
    data: {
      counts: {
        activeSources: sourcesRes.count ?? 0,
        articles: articlesRes.count ?? 0,
        openJobs: openJobsRes.count ?? 0,
        storedVideos: videosRes.count ?? 0,
      },
      attention,
      activeJobs: ((activeJobsRes.data ?? []) as unknown[]).map(toJobItem),
      recentLogs: (logsRes.data ?? []) as unknown as LogRow[],
    },
  };
}

export async function getJobs(
  supabase: SupabaseClient,
  filter: QueueFilter,
): Promise<QueryResult<{ counts: QueueCounts; jobs: JobListItem[]; totalInView: number }>> {
  const countByStatuses = (statuses: readonly JobRow["status"][]) =>
    supabase
      .from("video_jobs")
      .select("id", { count: "exact", head: true })
      .in("status", [...statuses]);

  const baseList = supabase
    .from("video_jobs")
    .select(JOB_COLUMNS)
    .order("updated_at", { ascending: false })
    .limit(50);
  const listQuery =
    filter === "semua"
      ? baseList
      : baseList.in("status", [...QUEUE_FILTER_STATUSES[filter]]);

  const [runningRes, attentionRes, finishedRes, listRes] = await Promise.all([
    countByStatuses(RUNNING_STATUSES),
    countByStatuses(ATTENTION_STATUSES),
    countByStatuses(FINISHED_STATUSES),
    listQuery,
  ]);

  const firstError = [runningRes, attentionRes, finishedRes, listRes].find(
    (result) => result.error,
  )?.error;
  if (firstError) {
    return { ok: false, message: firstError.message };
  }

  const counts: QueueCounts = {
    berjalan: runningRes.count ?? 0,
    perhatian: attentionRes.count ?? 0,
    selesai: finishedRes.count ?? 0,
    semua: (runningRes.count ?? 0) + (attentionRes.count ?? 0) + (finishedRes.count ?? 0),
  };

  return {
    ok: true,
    data: {
      counts,
      jobs: ((listRes.data ?? []) as unknown[]).map(toJobItem),
      totalInView: counts[filter],
    },
  };
}

export async function getLogs(supabase: SupabaseClient): Promise<QueryResult<LogRow[]>> {
  const { data, error } = await supabase
    .from("workflow_logs")
    .select(LOG_COLUMNS)
    .order("created_at", { ascending: false })
    .limit(50);

  if (error) {
    return { ok: false, message: error.message };
  }

  return { ok: true, data: (data ?? []) as unknown as LogRow[] };
}

export const SOURCE_COLUMNS =
  "id, name, feed_url, website_url, category, language, enabled, health_status, last_synced_at, last_success_at, last_error, feed_title, feed_item_count, archive_checked_at, archive_oldest_at, sitemap_url, created_at";

function joinedSourceName(raw: unknown): string | null {
  if (Array.isArray(raw)) {
    const first = raw[0] as { name?: unknown } | undefined;
    return first && typeof first.name === "string" ? first.name : null;
  }
  if (raw && typeof raw === "object" && "name" in raw) {
    const name = (raw as { name?: unknown }).name;
    return typeof name === "string" ? name : null;
  }
  return null;
}

export async function getSources(supabase: SupabaseClient): Promise<QueryResult<SourceRow[]>> {
  const { data, error } = await supabase
    .from("rss_sources")
    .select(SOURCE_COLUMNS)
    .order("name");

  if (error) {
    return { ok: false, message: error.message };
  }
  return { ok: true, data: (data ?? []) as unknown as SourceRow[] };
}

export async function getArticles(
  supabase: SupabaseClient,
  limit = 50,
): Promise<QueryResult<ArticleRow[]>> {
  const [articlesRes, jobsRes] = await Promise.all([
    supabase
      .from("articles")
      .select(
        "id, source_id, title, canonical_url, published_at, wib_published_date, status, extraction_status, extraction_method, extraction_error, near_duplicate_of, discovered_at, rss_sources(name)",
      )
      .order("discovered_at", { ascending: false })
      .limit(limit),
    supabase
      .from("video_jobs")
      .select("id, article_id")
      .not("status", "in", CLOSED_JOB_FILTER)
      .order("created_at"),
  ]);

  const error = articlesRes.error ?? jobsRes.error;
  if (error) {
    return { ok: false, message: error.message };
  }
  const openJobs = new Map<string, string>();
  for (const job of (jobsRes.data ?? []) as { id: string; article_id: string }[]) {
    if (!openJobs.has(job.article_id)) {
      openJobs.set(job.article_id, job.id);
    }
  }
  const rows = (
    (articlesRes.data ?? []) as unknown as (ArticleRow & { rss_sources?: unknown })[]
  ).map((row) => ({
    ...row,
    sourceName: joinedSourceName(row.rss_sources),
    openJobId: openJobs.get(row.id) ?? null,
  }));
  return { ok: true, data: rows };
}

export async function getIngestionRuns(
  supabase: SupabaseClient,
  limit = 20,
): Promise<QueryResult<IngestionRunRow[]>> {
  const { data, error } = await supabase
    .from("ingestion_runs")
    .select(
      "id, source_id, trigger, status, range_from, range_to, items_found, items_imported, items_skipped_video, items_skipped_duplicate, items_skipped_cap, items_failed, error, created_at, finished_at, rss_sources(name)",
    )
    .order("created_at", { ascending: false })
    .limit(limit);

  if (error) {
    return { ok: false, message: error.message };
  }
  const rows = ((data ?? []) as unknown as (IngestionRunRow & { rss_sources?: unknown })[]).map(
    (row) => ({ ...row, sourceName: joinedSourceName(row.rss_sources) }),
  );
  return { ok: true, data: rows };
}

const JOB_DETAIL_COLUMNS =
  "id, article_id, production_mode, status, current_stage, progress, priority, retry_count, max_retries, last_error, lease_owner, lease_expires_at, created_at, updated_at, completed_at, articles(title, canonical_url)";

function joinedArticle(raw: unknown): { title: string | null; url: string | null } {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (value && typeof value === "object") {
    const record = value as { title?: unknown; canonical_url?: unknown };
    return {
      title: typeof record.title === "string" ? record.title : null,
      url: typeof record.canonical_url === "string" ? record.canonical_url : null,
    };
  }
  return { title: null, url: null };
}

export async function getJobDetail(
  supabase: SupabaseClient,
  jobId: string,
): Promise<QueryResult<JobDetail | null>> {
  const { data, error } = await supabase
    .from("video_jobs")
    .select(JOB_DETAIL_COLUMNS)
    .eq("id", jobId)
    .maybeSingle();

  if (error) {
    return { ok: false, message: error.message };
  }
  if (!data) {
    return { ok: true, data: null };
  }
  const row = data as unknown as JobRow & { articles?: unknown };
  const article = joinedArticle(row.articles);
  return {
    ok: true,
    data: {
      ...row,
      progress: Number(row.progress ?? 0),
      articleTitle: article.title,
      articleUrl: article.url,
    },
  };
}

export async function getArticleAnalysis(
  supabase: SupabaseClient,
  articleId: string,
): Promise<QueryResult<AnalysisRow | null>> {
  const { data, error } = await supabase
    .from("article_analysis")
    .select("*")
    .eq("article_id", articleId)
    .maybeSingle();

  if (error) {
    return { ok: false, message: error.message };
  }
  return { ok: true, data: (data as unknown as AnalysisRow | null) ?? null };
}

export async function getScripts(
  supabase: SupabaseClient,
  articleId: string,
): Promise<QueryResult<ScriptRow[]>> {
  const { data, error } = await supabase
    .from("video_scripts")
    .select("*")
    .eq("article_id", articleId)
    .order("version", { ascending: false });

  if (error) {
    return { ok: false, message: error.message };
  }
  return { ok: true, data: (data ?? []) as unknown as ScriptRow[] };
}

export async function getScenes(
  supabase: SupabaseClient,
  jobId: string,
): Promise<QueryResult<SceneRow[]>> {
  const { data, error } = await supabase
    .from("video_scenes")
    .select("*")
    .eq("job_id", jobId)
    .order("scene_order");

  if (error) {
    return { ok: false, message: error.message };
  }
  return { ok: true, data: (data ?? []) as unknown as SceneRow[] };
}
