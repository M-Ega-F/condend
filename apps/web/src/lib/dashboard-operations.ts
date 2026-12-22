

import { revalidatePath } from "next/cache";

import type { ActionState } from "@/lib/action-state";
import type { AdminContext } from "@/lib/auth";
import { getManualClipSettings } from "@/lib/manual-clips";
import { deleteMediaObject } from "@/lib/media-storage";
import type { JobStatus } from "@/lib/types";

const DASHBOARD_PATHS = [
  "/",
  "/sumber",
  "/artikel",
  "/antrean",
  "/video",
  "/aktivitas",
  "/gagal",
  "/pengaturan",
  "/biaya",
] as const;

const REGENERATE_JOB_STATUSES: readonly JobStatus[] = ["completed", "failed", "cancelled"];

function revalidateDashboard(): void {
  for (const path of DASHBOARD_PATHS) {
    revalidatePath(path);
  }
}

function cleanUrl(value: FormDataEntryValue | null): string | null {
  const raw = typeof value === "string" ? value.trim() : "";
  if (!raw) {
    return null;
  }
  try {
    const url = new URL(raw);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return null;
    }
    return url.toString();
  } catch {
    return null;
  }
}

function cleanDate(value: FormDataEntryValue | null): string | null {
  const raw = typeof value === "string" ? value.trim() : "";
  return /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : null;
}

function describeDbError(message: string): string {
  if (/duplicate key|already exists/i.test(message)) {
    return "Data itu sudah ada, misalnya URL feed yang sama.";
  }
  if (/row-level security|permission denied/i.test(message)) {
    return "Akun ini tidak punya izin admin untuk tindakan tersebut.";
  }
  return message;
}

export async function addSourceAction(context: AdminContext,
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase } = context;
  const name = String(formData.get("name") ?? "").trim();
  const feedUrl = cleanUrl(formData.get("feed_url"));
  const websiteUrl = cleanUrl(formData.get("website_url"));
  const category = String(formData.get("category") ?? "").trim() || null;
  const language = formData.get("language") === "en" ? "en" : "id";

  if (!name) {
    return { ok: false, message: "Nama sumber wajib diisi." };
  }
  if (!feedUrl) {
    return { ok: false, message: "URL feed harus berupa alamat http atau https yang valid." };
  }

  const { error } = await supabase.from("rss_sources").insert({
    name,
    feed_url: feedUrl,
    website_url: websiteUrl,
    category,
    language,
  });
  if (error) {
    return { ok: false, message: describeDbError(error.message) };
  }
  revalidateDashboard();
  return { ok: true, message: `Sumber ${name} ditambahkan.` };
}

export async function toggleSourceAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const id = String(formData.get("id") ?? "");
  const enabled = formData.get("enabled") === "1";
  if (!id) {
    return;
  }
  const { error } = await supabase.from("rss_sources").update({ enabled }).eq("id", id);
  if (error) {
    throw new Error(describeDbError(error.message));
  }
  revalidateDashboard();
}

export async function deleteSourceAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const id = String(formData.get("id") ?? "");
  if (!id) {
    return;
  }
  const { error } = await supabase.from("rss_sources").delete().eq("id", id);
  if (error) {
    throw new Error(describeDbError(error.message));
  }
  revalidateDashboard();
}

export async function pollSourceAction(context: AdminContext,
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase, userId } = context;
  const sourceId = String(formData.get("source_id") ?? "").trim() || null;
  const { error } = await supabase.from("ingestion_runs").insert({
    source_id: sourceId,
    trigger: "manual",
    status: "queued",
    requested_by: userId,
  });
  if (error) {
    return { ok: false, message: describeDbError(error.message) };
  }
  revalidateDashboard();
  return {
    ok: true,
    message: "Permintaan pengambilan dikirim. Worker memprosesnya saat antrean dicek.",
  };
}

export async function queueImportAction(context: AdminContext,
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase, userId } = context;
  const sourceId = String(formData.get("source_id") ?? "").trim() || null;
  const rangeFrom = cleanDate(formData.get("range_from"));
  const rangeTo = cleanDate(formData.get("range_to"));

  if (!rangeFrom || !rangeTo) {
    return { ok: false, message: "Isi tanggal awal dan tanggal akhir." };
  }
  if (rangeFrom > rangeTo) {
    return { ok: false, message: "Tanggal awal tidak boleh setelah tanggal akhir." };
  }

  const { error } = await supabase.from("ingestion_runs").insert({
    source_id: sourceId,
    trigger: "historical",
    status: "queued",
    range_from: rangeFrom,
    range_to: rangeTo,
    requested_by: userId,
  });
  if (error) {
    return { ok: false, message: describeDbError(error.message) };
  }
  revalidateDashboard();
  return {
    ok: true,
    message: `Impor historis ${rangeFrom} sampai ${rangeTo} dikirim ke antrean. Maksimal 5 artikel per hari WIB.`,
  };
}

export async function enqueueJobAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const articleId = String(formData.get("article_id") ?? "");
  if (!articleId) {
    return;
  }
  const { data: existing, error: lookupError } = await supabase
    .from("video_jobs")
    .select("id")
    .eq("article_id", articleId)
    .not("status", "in", "(completed,failed,cancelled)")
    .limit(1)
    .maybeSingle();
  if (lookupError) {
    throw new Error(describeDbError(lookupError.message));
  }
  if (!existing) {
    const { error } = await supabase.from("video_jobs").insert({ article_id: articleId });
    if (error) {
      throw new Error(describeDbError(error.message));
    }
  }
  revalidateDashboard();
}

export async function approveContentAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase, userId } = context;
  const jobId = String(formData.get("job_id") ?? "");
  const scriptId = String(formData.get("script_id") ?? "");
  if (!jobId || !scriptId) {
    return;
  }
  const script = await supabase
    .from("video_scripts")
    .update({
      status: "approved",
      approved_by: userId,
      approved_at: new Date().toISOString(),
    })
    .eq("id", scriptId);
  if (script.error) {
    throw new Error(describeDbError(script.error.message));
  }
  const jobLookup = await supabase
    .from("video_jobs")
    .select("production_mode")
    .eq("id", jobId)
    .maybeSingle();
  if (jobLookup.error) {
    throw new Error(describeDbError(jobLookup.error.message));
  }
  const isManual =
    (jobLookup.data as { production_mode?: string } | null)?.production_mode === "manual_clips";
  let manualDeadline: string | null = null;
  if (isManual) {
    const settings = await getManualClipSettings(supabase);
    manualDeadline =
      settings.deadlineDays > 0
        ? new Date(Date.now() + settings.deadlineDays * 86_400_000).toISOString()
        : null;
  }
  const job = await supabase
    .from("video_jobs")
    .update(
      isManual
        ? {
            status: "awaiting_manual_assets",
            current_stage: "awaiting_manual_assets",
            progress: 50,
            manual_deadline_at: manualDeadline,
            last_error: null,
            lease_owner: null,
            lease_expires_at: null,
          }
        : {
            status: "approved",
            current_stage: "approved",
            progress: 45,
            last_error: null,
            lease_owner: null,
            lease_expires_at: null,
          },
    )
    .eq("id", jobId);
  if (job.error) {
    throw new Error(describeDbError(job.error.message));
  }
  revalidatePath(`/antrean/${jobId}`);
  revalidateDashboard();
}

export async function finalizeManualUploadAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const jobId = String(formData.get("job_id") ?? "");
  if (!jobId) {
    return;
  }
  const { data, error } = await supabase.rpc("finalize_manual_assets", { p_job_id: jobId });
  if (error) {
    throw new Error(describeDbError(error.message));
  }
  const result = data as {
    ok?: boolean;
    reason?: string;
    missing?: number;
    total?: number;
  } | null;
  if (!result?.ok) {
    if (result?.reason === "missing_clips") {
      throw new Error(
        `Masih ada ${result.missing ?? "?"} dari ${result.total ?? "?"} scene tanpa klip.`,
      );
    }
    if (result?.reason === "wrong_status") {
      throw new Error("Job tidak sedang menunggu klip manual.");
    }
    if (result?.reason === "no_scenes") {
      throw new Error("Job ini belum punya scene.");
    }
    throw new Error(`Tidak dapat menyelesaikan upload: ${result?.reason ?? "alasan tidak dikenal"}.`);
  }
  revalidatePath(`/antrean/${jobId}`);
  revalidateDashboard();
}

export async function rejectScriptAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const jobId = String(formData.get("job_id") ?? "");
  const scriptId = String(formData.get("script_id") ?? "");
  if (!jobId || !scriptId) {
    return;
  }
  const script = await supabase
    .from("video_scripts")
    .update({ status: "rejected" })
    .eq("id", scriptId);
  if (script.error) {
    throw new Error(describeDbError(script.error.message));
  }
  const job = await supabase
    .from("video_jobs")
    .update({
      status: "queued",
      current_stage: "script_generating",
      progress: 0,
      last_error: null,
      lease_owner: null,
      lease_expires_at: null,
    })
    .eq("id", jobId);
  if (job.error) {
    throw new Error(describeDbError(job.error.message));
  }
  revalidatePath(`/antrean/${jobId}`);
  revalidateDashboard();
}

export async function regenerateStoryboardAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const jobId = String(formData.get("job_id") ?? "");
  if (!jobId) {
    return;
  }
  const scenes = await supabase.from("video_scenes").delete().eq("job_id", jobId);
  if (scenes.error) {
    throw new Error(describeDbError(scenes.error.message));
  }
  const job = await supabase
    .from("video_jobs")
    .update({
      status: "queued",
      current_stage: "storyboard_generating",
      progress: 0,
      last_error: null,
      lease_owner: null,
      lease_expires_at: null,
    })
    .eq("id", jobId);
  if (job.error) {
    throw new Error(describeDbError(job.error.message));
  }
  revalidatePath(`/antrean/${jobId}`);
  revalidateDashboard();
}

export async function regenerateVideoAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const videoId = String(formData.get("video_id") ?? "").trim();
  const formJobId = String(formData.get("job_id") ?? "").trim();

  let jobId = formJobId || null;
  if (videoId) {
    const { data: videoRow, error: videoError } = await supabase
      .from("generated_videos")
      .select("job_id")
      .eq("id", videoId)
      .maybeSingle();
    if (videoError) {
      throw new Error(describeDbError(videoError.message));
    }
    if (!videoRow) {
      throw new Error("Video tidak ditemukan.");
    }
    jobId = String((videoRow as { job_id: string }).job_id);
  }
  if (!jobId) {
    return;
  }

  const { data: jobRow, error: jobLookupError } = await supabase
    .from("video_jobs")
    .select("id, article_id, status, production_mode")
    .eq("id", jobId)
    .maybeSingle();
  if (jobLookupError) {
    throw new Error(describeDbError(jobLookupError.message));
  }
  if (!jobRow) {
    throw new Error("Job produksi tidak ditemukan.");
  }
  const job = jobRow as {
    id: string;
    article_id: string;
    status: JobStatus;
    production_mode: string;
  };
  if (!REGENERATE_JOB_STATUSES.includes(job.status)) {
    throw new Error(
      "Video hanya bisa diproduksi ulang setelah job selesai, gagal, atau dibatalkan.",
    );
  }

  const { data: scriptRow, error: scriptError } = await supabase
    .from("video_scripts")
    .select("id, status")
    .eq("article_id", job.article_id)
    .order("version", { ascending: false })
    .limit(1)
    .maybeSingle();
  if (scriptError) {
    throw new Error(describeDbError(scriptError.message));
  }
  if (!scriptRow || (scriptRow as { status: string }).status !== "approved") {
    throw new Error(
      "Script belum disetujui. Buka detail job untuk menyetujui script sebelum produksi ulang.",
    );
  }

  const assets = await supabase.from("media_assets").delete().eq("job_id", jobId);
  if (assets.error) {
    throw new Error(describeDbError(assets.error.message));
  }
  const isManual = job.production_mode === "manual_clips";
  const scenes = await supabase
    .from("video_scenes")
    .update({
      asset_id: null,
      generation_status: "pending",
      generation_error: null,
      start_seconds: null,
      ...(isManual
        ? { manual_asset_status: "pending", manual_asset_error: null }
        : {}),
    })
    .eq("job_id", jobId);
  if (scenes.error) {
    throw new Error(describeDbError(scenes.error.message));
  }
  const jobUpdate = await supabase
    .from("video_jobs")
    .update(
      isManual
        ? {
            status: "awaiting_manual_assets",
            current_stage: "awaiting_manual_assets",
            progress: 50,
            last_error: null,
            lease_owner: null,
            lease_expires_at: null,
            completed_at: null,
          }
        : {
            status: "approved",
            current_stage: "approved",
            progress: 45,
            last_error: null,
            lease_owner: null,
            lease_expires_at: null,
            completed_at: null,
          },
    )
    .eq("id", jobId);
  if (jobUpdate.error) {
    throw new Error(describeDbError(jobUpdate.error.message));
  }

  if (videoId) {
    revalidatePath(`/video/${videoId}`);
  }
  revalidatePath("/video");
  revalidatePath(`/antrean/${jobId}`);
  revalidateDashboard();
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? { ...(value as Record<string, unknown>) }
    : {};
}

function asNumber(value: FormDataEntryValue | null, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export async function retryJobAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const jobId = String(formData.get("job_id") ?? "");
  if (!jobId) {
    return;
  }
  const { data, error } = await supabase.rpc("retry_video_job", { p_job_id: jobId });
  if (error) {
    throw new Error(describeDbError(error.message));
  }
  const result = data as { ok?: boolean; reason?: string } | null;
  if (!result?.ok) {
    if (result?.reason === "wrong_status") {
      throw new Error("Job ini tidak dalam status gagal, dibatalkan, atau dijadwalkan ulang.");
    }
    if (result?.reason === "not_found") {
      throw new Error("Job tidak ditemukan.");
    }
    throw new Error(`Job tidak dapat diretur: ${result?.reason ?? "alasan tidak dikenal"}.`);
  }
  revalidatePath(`/antrean/${jobId}`);
  revalidateDashboard();
}

export async function cancelJobAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const jobId = String(formData.get("job_id") ?? "");
  if (!jobId) {
    return;
  }
  const { data, error } = await supabase.rpc("cancel_video_job", { p_job_id: jobId });
  if (error) {
    throw new Error(describeDbError(error.message));
  }
  const result = data as { ok?: boolean; reason?: string } | null;
  if (!result?.ok) {
    if (result?.reason === "already_finished") {
      throw new Error("Job ini sudah selesai, gagal, atau dibatalkan.");
    }
    if (result?.reason === "not_found") {
      throw new Error("Job tidak ditemukan.");
    }
    throw new Error(`Job tidak dapat dibatalkan: ${result?.reason ?? "alasan tidak dikenal"}.`);
  }
  revalidatePath(`/antrean/${jobId}`);
  revalidateDashboard();
}

export async function toggleKillSwitchAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const next = formData.get("next") === "1";
  const { error } = await supabase
    .from("app_settings")
    .upsert({ key: "kill_switch", value: next });
  if (error) {
    throw new Error(describeDbError(error.message));
  }
  revalidatePath("/biaya");
  revalidateDashboard();
}

export async function saveQuotaAction(context: AdminContext,
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase } = context;
  const dailyCap = Math.floor(asNumber(formData.get("daily_video_cap"), 10));
  if (dailyCap < 0 || dailyCap > 100) {
    return { ok: false, message: "Batas video harian harus antara 0 dan 100." };
  }
  const { data: current, error: readError } = await supabase
    .from("app_settings")
    .select("value")
    .eq("key", "quota_limits")
    .maybeSingle();
  if (readError) {
    return { ok: false, message: describeDbError(readError.message) };
  }
  const limits = asRecord((current as unknown as { value?: unknown } | null)?.value);
  const merge = (provider: string, patch: Record<string, number>): void => {
    limits[provider] = { ...asRecord(limits[provider]), ...patch };
  };
  merge("gemini", {
    daily_request_limit: Math.floor(asNumber(formData.get("gemini_daily_request_limit"), 200)),
  });
  merge("workers_ai", {
    daily_image_limit: Math.floor(asNumber(formData.get("workers_ai_daily_image_limit"), 60)),
  });
  merge("tts", {
    daily_character_limit: Math.floor(
      asNumber(formData.get("tts_daily_character_limit"), 60000),
    ),
  });
  merge("r2", { max_storage_gb: asNumber(formData.get("r2_max_storage_gb"), 10) });

  for (const [key, value] of [
    ["daily_video_cap", dailyCap],
    ["quota_limits", limits],
  ] as const) {
    const { error } = await supabase.from("app_settings").upsert({ key, value });
    if (error) {
      return { ok: false, message: describeDbError(error.message) };
    }
  }
  revalidatePath("/biaya");
  revalidateDashboard();
  return { ok: true, message: "Batas kuota dan video harian disimpan." };
}

export async function saveAiSettingsAction(context: AdminContext,
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase } = context;
  const model = String(formData.get("text_model") ?? "").trim();
  const promptVersion = String(formData.get("prompt_version") ?? "").trim();
  const imageProvider = String(formData.get("image_provider") ?? "").trim();
  const language = formData.get("language") === "en" ? "en" : "id";
  const tone = String(formData.get("tone") ?? "").trim() || "informatif";
  const approvalRequired = formData.get("auto_approve") !== "1";
  if (!model) {
    return { ok: false, message: "Model teks wajib diisi." };
  }
  if (!promptVersion) {
    return { ok: false, message: "Versi prompt wajib diisi." };
  }

  const { data: current, error: readError } = await supabase
    .from("app_settings")
    .select("key, value")
    .in("key", ["ai"]);
  if (readError) {
    return { ok: false, message: describeDbError(readError.message) };
  }
  const ai = asRecord((current ?? [])[0]?.value);
  ai.text_model = model;
  ai.prompt_version = promptVersion;
  if (imageProvider === "workers_ai" || imageProvider === "none") {
    ai.image_provider = imageProvider;
  }
  ai.image_fallback = "ai_horde";

  for (const [key, value] of [
    ["ai", ai],
    ["language", language],
    ["tone", tone],
    ["approval_required", approvalRequired],
  ] as const) {
    const { error } = await supabase.from("app_settings").upsert({ key, value });
    if (error) {
      return { ok: false, message: describeDbError(error.message) };
    }
  }
  revalidatePath("/pengaturan");
  revalidateDashboard();
  return { ok: true, message: "Pengaturan AI disimpan." };
}

export async function saveAutomationSettingsAction(context: AdminContext,
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase } = context;
  const raw = String(formData.get("whatsapp_numbers") ?? "");
  const numbers = [...new Set(raw.split(/[\s,;]+/).filter(Boolean).map((n) => n.replace(/^\+/, "")))];
  if (numbers.length > 100 || numbers.some((n) => !/^[1-9]\d{7,14}$/.test(n))) {
    return { ok: false, message: "Gunakan maksimal 100 nomor internasional, 8–15 digit per nomor." };
  }
  const enabled = formData.get("whatsapp_enabled") === "1";
  if (enabled && numbers.length === 0) {
    return { ok: false, message: "Tambahkan minimal satu nomor WhatsApp." };
  }
  const { error } = await supabase.from("app_settings").upsert([
    { key: "whatsapp", value: { enabled, numbers } },
    { key: "r2_auto_delete", value: formData.get("r2_auto_delete") === "1" },
  ]);
  if (error) return { ok: false, message: describeDbError(error.message) };
  revalidatePath("/pengaturan");
  return { ok: true, message: "Pengaturan otomatisasi disimpan." };
}

export async function saveVideoSettingsAction(context: AdminContext,
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase } = context;
  const durationMin = Math.floor(asNumber(formData.get("duration_min_seconds"), 45));
  const durationMax = Math.floor(asNumber(formData.get("duration_max_seconds"), 90));
  const scenesMin = Math.floor(asNumber(formData.get("scenes_min"), 3));
  const scenesMax = Math.floor(asNumber(formData.get("scenes_max"), 6));
  const retentionDays = Math.floor(asNumber(formData.get("retention_days"), 3));
  const defaultMode = formData.get("default_production_mode") === "manual_clips" ? "manual_clips" : "auto";

  if (durationMin < 10 || durationMax > 180 || durationMax < durationMin) {
    return { ok: false, message: "Durasi harus 10-180 detik dengan batas maksimal di atas minimal." };
  }
  if (scenesMin < 3 || scenesMax > 12 || scenesMax < scenesMin) {
    return { ok: false, message: "Jumlah scene harus 3-12 dengan maksimal di atas minimal." };
  }
  if (retentionDays < 1 || retentionDays > 365) {
    return { ok: false, message: "Retensi harus 1-365 hari." };
  }

  const { data: current, error: readError } = await supabase
    .from("app_settings")
    .select("key, value")
    .eq("key", "video")
    .maybeSingle();
  if (readError) {
    return { ok: false, message: describeDbError(readError.message) };
  }
  const video = asRecord((current as unknown as { value?: unknown } | null)?.value);
  video.duration_min_seconds = durationMin;
  video.duration_max_seconds = durationMax;
  video.scenes_min = scenesMin;
  video.scenes_max = scenesMax;

  for (const [key, value] of [
    ["video", video],
    ["default_production_mode", defaultMode],
    ["retention_days", retentionDays],
  ] as const) {
    const { error } = await supabase.from("app_settings").upsert({ key, value });
    if (error) {
      return { ok: false, message: describeDbError(error.message) };
    }
  }
  revalidatePath("/pengaturan");
  revalidateDashboard();
  return { ok: true, message: "Pengaturan video disimpan." };
}

export async function deleteVideoFileAction(context: AdminContext, formData: FormData): Promise<void> {
  const { supabase } = context;
  const videoId = String(formData.get("video_id") ?? "");
  if (!videoId) {
    return;
  }
  const { data, error } = await supabase
    .from("generated_videos")
    .select("id, storage_key, subtitle_key, deleted_at")
    .eq("id", videoId)
    .maybeSingle();
  if (error) {
    throw new Error(describeDbError(error.message));
  }
  if (!data) {
    throw new Error("Video tidak ditemukan.");
  }
  const row = data as {
    id: string;
    storage_key: string | null;
    subtitle_key: string | null;
    deleted_at: string | null;
  };
  if (row.deleted_at) {
    return;
  }
  for (const key of [row.storage_key, row.subtitle_key]) {
    if (key) {
      await deleteMediaObject(key);
    }
  }
  const { error: updateError } = await supabase
    .from("generated_videos")
    .update({ deleted_at: new Date().toISOString() })
    .eq("id", videoId);
  if (updateError) {
    throw new Error(describeDbError(updateError.message));
  }
  revalidatePath(`/video/${videoId}`);
  revalidatePath("/video");
  revalidateDashboard();
}
