import type { SupabaseClient } from "@supabase/supabase-js";

import {
  ATTENTION_LABELS,
  ATTENTION_STATUSES,
  FINISHED_STATUSES,
  QUEUE_FILTER_STATUSES,
  RUNNING_STATUSES,
  parseVideoSort,
  type AttentionStatus,
  type QueueFilter,
  type VideoSort,
} from "./labels";
import type {
  AnalysisRow,
  AppSettingRow,
  ArticleRow,
  GeneratedVideoRow,
  IngestionRunRow,
  JobDetail,
  JobRow,
  JobStatus,
  LogRow,
  MediaAssetRow,
  ProductionMode,
  ProviderUsageRow,
  QcDetails,
  QcStatus,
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
    completedToday: number;
    waitingManual: number;
  };
  dailyCap: number;
  usageToday: UsageToday[];
  attention: { status: AttentionStatus; count: number; label: string }[];
  activeJobs: JobListItem[];
  recentLogs: LogRow[];
};

export type UsageToday = {
  provider: string;
  usageType: string;
  units: number;
  unitLabel: string;
};

export type UsagePeriods = { today: number; week: number; month: number };

export type UsageGroup = {
  provider: string;
  usageType: string;
  unitLabel: string;
  periods: UsagePeriods;
  estimatedCostUsd: number;
};

export type UsageData = {
  groups: UsageGroup[];
  killSwitch: boolean;
  dailyCap: number;
  completedToday: number;
  quotaLimits: Record<string, Record<string, number>>;
};

export type LogFilters = { level: string; stage: string; provider: string };

export const SETTING_KEYS = [
  "language",
  "tone",
  "approval_required",
  "ai",
  "video",
  "default_production_mode",
  "retention_days",
  "daily_video_cap",
  "kill_switch",
  "quota_limits",
  "whatsapp",
  "r2_auto_delete",
] as const;

export type QueueCounts = Record<QueueFilter, number>;

const JOB_COLUMNS =
  "id, article_id, production_mode, status, current_stage, progress, priority, retry_count, max_retries, last_error, lease_owner, lease_expires_at, created_at, updated_at, completed_at, articles(title)";
const LOG_COLUMNS = "id, job_id, stage, level, message, provider, created_at";
const CLOSED_JOB_FILTER = "(completed,failed,cancelled)";
const USAGE_COLUMNS =
  "id, provider, usage_type, units, unit_label, estimated_cost_usd, job_id, recorded_at";

function startOfToday(now = new Date()): Date {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

function aggregateUsageGroups(rows: ProviderUsageRow[], now = new Date()): UsageGroup[] {
  const dayStart = startOfToday(now);
  const weekStart = new Date(dayStart);
  weekStart.setDate(dayStart.getDate() - 6);
  const monthStart = new Date(dayStart);
  monthStart.setDate(dayStart.getDate() - 29);
  const groups = new Map<string, UsageGroup>();
  for (const row of rows) {
    const units = Number(row.units);
    if (!Number.isFinite(units)) {
      continue;
    }
    const key = `${row.provider}|${row.usage_type}`;
    const group: UsageGroup = groups.get(key) ?? {
      provider: row.provider,
      usageType: row.usage_type,
      unitLabel: row.unit_label,
      periods: { today: 0, week: 0, month: 0 },
      estimatedCostUsd: 0,
    };
    const at = new Date(row.recorded_at).getTime();
    if (at >= dayStart.getTime()) {
      group.periods.today += units;
    }
    if (at >= weekStart.getTime()) {
      group.periods.week += units;
    }
    if (at >= monthStart.getTime()) {
      group.periods.month += units;
    }
    group.estimatedCostUsd += Number(row.estimated_cost_usd) || 0;
    groups.set(key, group);
  }
  return [...groups.values()].sort(
    (left, right) =>
      left.provider.localeCompare(right.provider) ||
      left.usageType.localeCompare(right.usageType),
  );
}

function usageToday(groups: UsageGroup[]): UsageToday[] {
  return groups
    .filter((group) => group.periods.today > 0)
    .map((group) => ({
      provider: group.provider,
      usageType: group.usageType,
      units: group.periods.today,
      unitLabel: group.unitLabel,
    }));
}

function asQuotaLimits(value: unknown): Record<string, Record<string, number>> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return {};
  }
  const result: Record<string, Record<string, number>> = {};
  for (const [provider, limits] of Object.entries(value as Record<string, unknown>)) {
    if (!limits || typeof limits !== "object" || Array.isArray(limits)) {
      continue;
    }
    const parsed: Record<string, number> = {};
    for (const [key, raw] of Object.entries(limits as Record<string, unknown>)) {
      const number = Number(raw);
      if (Number.isFinite(number) && number >= 0) {
        parsed[key] = number;
      }
    }
    result[provider] = parsed;
  }
  return result;
}

function settingNumber(value: unknown, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : fallback;
}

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
  const todayStart = startOfToday();
  const [
    sourcesRes,
    articlesRes,
    openJobsRes,
    videosRes,
    completedTodayRes,
    waitingManualRes,
    attentionRes,
    activeJobsRes,
    logsRes,
    capRes,
    usageRes,
  ] = await Promise.all([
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
    supabase
      .from("video_jobs")
      .select("id", { count: "exact", head: true })
      .eq("status", "completed")
      .gte("completed_at", todayStart.toISOString()),
    supabase
      .from("video_jobs")
      .select("id", { count: "exact", head: true })
      .eq("status", "awaiting_manual_assets"),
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
    supabase.from("app_settings").select("value").eq("key", "daily_video_cap").maybeSingle(),
    supabase
      .from("provider_usage")
      .select(USAGE_COLUMNS)
      .gte("recorded_at", todayStart.toISOString())
      .limit(2000),
  ]);

  const firstError = [
    sourcesRes,
    articlesRes,
    openJobsRes,
    videosRes,
    completedTodayRes,
    waitingManualRes,
    attentionRes,
    activeJobsRes,
    logsRes,
    capRes,
    usageRes,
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

  const capValue = (capRes.data as unknown as { value?: unknown } | null)?.value;
  const groups = aggregateUsageGroups((usageRes.data ?? []) as unknown as ProviderUsageRow[]);

  return {
    ok: true,
    data: {
      counts: {
        activeSources: sourcesRes.count ?? 0,
        articles: articlesRes.count ?? 0,
        openJobs: openJobsRes.count ?? 0,
        storedVideos: videosRes.count ?? 0,
        completedToday: completedTodayRes.count ?? 0,
        waitingManual: waitingManualRes.count ?? 0,
      },
      dailyCap: settingNumber(capValue, 10),
      usageToday: usageToday(groups),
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

export function parseLogFilters(
  params: Record<string, string | string[] | undefined>,
): LogFilters {
  const pick = (key: string): string => {
    const value = params[key];
    return typeof value === "string" ? value.trim() : "";
  };
  const level = pick("level");
  return {
    level: ["debug", "info", "warning", "error"].includes(level) ? level : "",
    stage: pick("stage").slice(0, 60),
    provider: pick("provider").slice(0, 60),
  };
}

export async function getLogs(
  supabase: SupabaseClient,
  filters: LogFilters = { level: "", stage: "", provider: "" },
): Promise<QueryResult<LogRow[]>> {
  let query = supabase
    .from("workflow_logs")
    .select(LOG_COLUMNS)
    .order("created_at", { ascending: false })
    .limit(50);
  if (filters.level) {
    query = query.eq("level", filters.level);
  }
  if (filters.stage) {
    query = query.ilike("stage", `%${filters.stage}%`);
  }
  if (filters.provider) {
    query = query.ilike("provider", `%${filters.provider}%`);
  }
  const { data, error } = await query;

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
  "id, article_id, production_mode, status, current_stage, progress, priority, retry_count, max_retries, last_error, lease_owner, lease_expires_at, manual_deadline_at, created_at, updated_at, completed_at, articles(title, canonical_url)";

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

export async function getJobLogs(
  supabase: SupabaseClient,
  jobId: string,
  limit = 50,
): Promise<QueryResult<LogRow[]>> {
  const { data, error } = await supabase
    .from("workflow_logs")
    .select(LOG_COLUMNS)
    .eq("job_id", jobId)
    .order("created_at", { ascending: false })
    .limit(limit);

  if (error) {
    return { ok: false, message: error.message };
  }
  return { ok: true, data: (data ?? []) as unknown as LogRow[] };
}

export async function getJobAssets(
  supabase: SupabaseClient,
  jobId: string,
): Promise<QueryResult<MediaAssetRow[]>> {
  const { data, error } = await supabase
    .from("media_assets")
    .select("*")
    .eq("job_id", jobId)
    .is("deleted_at", null)
    .order("created_at");

  if (error) {
    return { ok: false, message: error.message };
  }
  return { ok: true, data: (data ?? []) as unknown as MediaAssetRow[] };
}

const GENERATED_VIDEO_COLUMNS =
  "id, job_id, article_id, storage_key, thumbnail_key, subtitle_key, duration_seconds, width, height, fps, file_size_bytes, qc_status, qc_details, published_at, publish_target, deleted_at, created_at";

export async function getGeneratedVideoForJob(
  supabase: SupabaseClient,
  jobId: string,
): Promise<QueryResult<GeneratedVideoRow | null>> {
  const { data, error } = await supabase
    .from("generated_videos")
    .select(GENERATED_VIDEO_COLUMNS)
    .eq("job_id", jobId)
    .maybeSingle();

  if (error) {
    return { ok: false, message: error.message };
  }
  return { ok: true, data: (data as unknown as GeneratedVideoRow | null) ?? null };
}

export type VideoLibraryItem = GeneratedVideoRow & {
  articleTitle: string | null;
  articleUrl: string | null;
  sourceId: string | null;
  sourceName: string | null;
  sourceCategory: string | null;
  productionMode: ProductionMode | null;
  jobStatus: JobStatus | null;
  jobCurrentStage: string | null;
};

export type VideoLibraryData = {
  videos: VideoLibraryItem[];
  totalAll: number;
  totalInView: number;
  categories: string[];
  sources: { id: string; name: string }[];
  retentionDays: number;
};

export type VideoLibraryFilters = {
  q: string;
  category: string;
  source: string;
  mode: ProductionMode | "";
  qc: QcStatus | "";
  retention: "tersedia" | "terhapus" | "";
  sort: VideoSort;
};

const VIDEO_LIBRARY_COLUMNS = `${GENERATED_VIDEO_COLUMNS}, articles(title, canonical_url, source_id, rss_sources(id, name, category)), video_jobs(production_mode, status, current_stage)`;

function firstJoined(raw: unknown): Record<string, unknown> | null {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (value && typeof value === "object") {
    return value as Record<string, unknown>;
  }
  return null;
}

function stringOrNull(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function toVideoLibraryItem(raw: unknown): VideoLibraryItem {
  const row = raw as GeneratedVideoRow & {
    articles?: unknown;
    video_jobs?: unknown;
  };
  const article = firstJoined(row.articles);
  const source = article ? firstJoined(article.rss_sources) : null;
  const job = firstJoined(row.video_jobs);
  return {
    id: row.id,
    job_id: row.job_id,
    article_id: row.article_id,
    storage_key: row.storage_key,
    thumbnail_key: row.thumbnail_key,
    subtitle_key: row.subtitle_key,
    duration_seconds: row.duration_seconds,
    width: row.width,
    height: row.height,
    fps: row.fps,
    file_size_bytes: row.file_size_bytes,
    qc_status: row.qc_status,
    qc_details: (row.qc_details ?? {}) as QcDetails,
    published_at: row.published_at,
    publish_target: row.publish_target,
    deleted_at: row.deleted_at,
    created_at: row.created_at,
    articleTitle: article ? stringOrNull(article.title) : null,
    articleUrl: article ? stringOrNull(article.canonical_url) : null,
    sourceId: article ? stringOrNull(article.source_id) : null,
    sourceName: source ? stringOrNull(source.name) : null,
    sourceCategory: source ? stringOrNull(source.category) : null,
    productionMode: job ? (stringOrNull(job.production_mode) as ProductionMode | null) : null,
    jobStatus: job ? (stringOrNull(job.status) as JobStatus | null) : null,
    jobCurrentStage: job ? stringOrNull(job.current_stage) : null,
  };
}

export function parseVideoLibraryFilters(
  params: Record<string, string | string[] | undefined>,
): VideoLibraryFilters {
  const pick = (key: string): string => {
    const value = params[key];
    return typeof value === "string" ? value.trim() : "";
  };
  const mode = pick("mode");
  const qc = pick("qc");
  const retention = pick("retensi");
  return {
    q: pick("q"),
    category: pick("kategori"),
    source: pick("sumber"),
    mode: mode === "auto" || mode === "manual_clips" ? mode : "",
    qc: qc === "passed" || qc === "failed" || qc === "pending" ? qc : "",
    retention:
      retention === "tersedia" || retention === "terhapus" ? retention : "",
    sort: parseVideoSort(pick("urut")),
  };
}

export async function getVideoLibrary(
  supabase: SupabaseClient,
  filters: VideoLibraryFilters,
): Promise<QueryResult<VideoLibraryData>> {
  const [videosRes, retentionRes] = await Promise.all([
    supabase
      .from("generated_videos")
      .select(VIDEO_LIBRARY_COLUMNS)
      .order("created_at", { ascending: filters.sort === "terlama" })
      .limit(200),
    supabase.from("app_settings").select("value").eq("key", "retention_days").maybeSingle(),
  ]);

  const error = videosRes.error ?? retentionRes.error;
  if (error) {
    return { ok: false, message: error.message };
  }

  const all = ((videosRes.data ?? []) as unknown[]).map(toVideoLibraryItem);
  const categories = Array.from(
    new Set(all.map((item) => item.sourceCategory).filter((value): value is string => Boolean(value))),
  ).sort((left, right) => left.localeCompare(right, "id"));
  const sourceMap = new Map<string, string>();
  for (const item of all) {
    if (item.sourceId && !sourceMap.has(item.sourceId)) {
      sourceMap.set(item.sourceId, item.sourceName ?? "Sumber tidak diketahui");
    }
  }
  const sources = Array.from(sourceMap.entries())
    .map(([id, name]) => ({ id, name }))
    .sort((left, right) => left.name.localeCompare(right.name, "id"));

  const query = filters.q.toLowerCase();
  const filtered = all.filter((item) => {
    if (query && !(item.articleTitle ?? "").toLowerCase().includes(query)) {
      return false;
    }
    if (filters.category && item.sourceCategory !== filters.category) {
      return false;
    }
    if (filters.source && item.sourceId !== filters.source) {
      return false;
    }
    if (filters.mode && item.productionMode !== filters.mode) {
      return false;
    }
    if (filters.qc && item.qc_status !== filters.qc) {
      return false;
    }
    if (filters.retention === "tersedia" && item.deleted_at) {
      return false;
    }
    if (filters.retention === "terhapus" && !item.deleted_at) {
      return false;
    }
    return true;
  });

  const retentionValue = (retentionRes.data as unknown as { value?: unknown } | null)?.value;
  const parsedDays = Number(retentionValue);
  const retentionDays =
    Number.isFinite(parsedDays) && parsedDays >= 1 ? Math.floor(parsedDays) : 3;

  return {
    ok: true,
    data: {
      videos: filtered,
      totalAll: all.length,
      totalInView: filtered.length,
      categories,
      sources,
      retentionDays,
    },
  };
}

export async function getRetentionDays(supabase: SupabaseClient): Promise<number> {
  const { data, error } = await supabase
    .from("app_settings")
    .select("value")
    .eq("key", "retention_days")
    .maybeSingle();
  if (error) {
    return 3;
  }
  const value = (data as unknown as { value?: unknown } | null)?.value;
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed >= 1 ? Math.floor(parsed) : 3;
}

export async function getVideoDetail(
  supabase: SupabaseClient,
  videoId: string,
): Promise<QueryResult<VideoLibraryItem | null>> {
  const { data, error } = await supabase
    .from("generated_videos")
    .select(VIDEO_LIBRARY_COLUMNS)
    .eq("id", videoId)
    .maybeSingle();

  if (error) {
    return { ok: false, message: error.message };
  }
  return {
    ok: true,
    data: data ? toVideoLibraryItem(data) : null,
  };
}

export async function getFailedJobs(
  supabase: SupabaseClient,
): Promise<QueryResult<JobListItem[]>> {
  const { data, error } = await supabase
    .from("video_jobs")
    .select(JOB_COLUMNS)
    .eq("status", "failed")
    .order("updated_at", { ascending: false })
    .limit(50);

  if (error) {
    return { ok: false, message: error.message };
  }
  return { ok: true, data: ((data ?? []) as unknown[]).map(toJobItem) };
}

export async function getSettings(
  supabase: SupabaseClient,
): Promise<QueryResult<Record<string, unknown>>> {
  const { data, error } = await supabase
    .from("app_settings")
    .select("key, value")
    .in("key", [...SETTING_KEYS]);

  if (error) {
    return { ok: false, message: error.message };
  }
  const values: Record<string, unknown> = {};
  for (const row of (data ?? []) as unknown as AppSettingRow[]) {
    values[row.key] = row.value;
  }
  return { ok: true, data: values };
}

export async function getUsageData(
  supabase: SupabaseClient,
): Promise<QueryResult<UsageData>> {
  const now = new Date();
  const monthStart = startOfToday(now);
  monthStart.setDate(monthStart.getDate() - 29);
  const [usageRes, settingsRes, completedRes] = await Promise.all([
    supabase
      .from("provider_usage")
      .select(USAGE_COLUMNS)
      .gte("recorded_at", monthStart.toISOString())
      .order("recorded_at", { ascending: false })
      .limit(5000),
    supabase
      .from("app_settings")
      .select("key, value")
      .in("key", ["kill_switch", "daily_video_cap", "quota_limits"]),
    supabase
      .from("video_jobs")
      .select("id", { count: "exact", head: true })
      .eq("status", "completed")
      .gte("completed_at", startOfToday(now).toISOString()),
  ]);

  const error = usageRes.error ?? settingsRes.error ?? completedRes.error;
  if (error) {
    return { ok: false, message: error.message };
  }

  const settings = new Map(
    ((settingsRes.data ?? []) as unknown as AppSettingRow[]).map((row) => [row.key, row.value]),
  );
  return {
    ok: true,
    data: {
      groups: aggregateUsageGroups(
        (usageRes.data ?? []) as unknown as ProviderUsageRow[],
        now,
      ),
      killSwitch: Boolean(settings.get("kill_switch")),
      dailyCap: settingNumber(settings.get("daily_video_cap"), 10),
      completedToday: completedRes.count ?? 0,
      quotaLimits: asQuotaLimits(settings.get("quota_limits")),
    },
  };
}
