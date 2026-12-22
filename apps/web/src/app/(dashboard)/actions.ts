"use server";

import { revalidatePath } from "next/cache";

import type { ActionState } from "@/lib/action-state";
import { requireAdmin } from "@/lib/auth";
import { getManualClipSettings } from "@/lib/manual-clips";
import type { JobStatus } from "@/lib/types";

const DASHBOARD_PATHS = ["/", "/sumber", "/artikel", "/antrean", "/video", "/aktivitas"] as const;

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

export async function addSourceAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase } = await requireAdmin();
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

export async function toggleSourceAction(formData: FormData): Promise<void> {
  const { supabase } = await requireAdmin();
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

export async function deleteSourceAction(formData: FormData): Promise<void> {
  const { supabase } = await requireAdmin();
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

export async function pollSourceAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase, userId } = await requireAdmin();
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

export async function queueImportAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const { supabase, userId } = await requireAdmin();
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

export async function enqueueJobAction(formData: FormData): Promise<void> {
  const { supabase } = await requireAdmin();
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

export async function approveContentAction(formData: FormData): Promise<void> {
  const { supabase, userId } = await requireAdmin();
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

export async function finalizeManualUploadAction(formData: FormData): Promise<void> {
  const { supabase } = await requireAdmin();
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

export async function rejectScriptAction(formData: FormData): Promise<void> {
  const { supabase } = await requireAdmin();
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

export async function regenerateStoryboardAction(formData: FormData): Promise<void> {
  const { supabase } = await requireAdmin();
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

export async function regenerateVideoAction(formData: FormData): Promise<void> {
  const { supabase } = await requireAdmin();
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
