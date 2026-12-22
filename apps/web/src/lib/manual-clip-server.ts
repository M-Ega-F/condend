import type { SupabaseClient } from "@supabase/supabase-js";

export const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type ManualUploadJob = { id: string; production_mode: string; status: string };

export type ManualUploadScene = {
  id: string;
  job_id: string;
  scene_order: number;
  asset_id: string | null;
  manual_asset_status: string;
};

export type ManualUploadContext = { job: ManualUploadJob; scene: ManualUploadScene };

export type ManualContextError = { error: string; status: number };

export async function loadManualUploadContext(
  supabase: SupabaseClient,
  jobId: string,
  sceneId: string,
  { requireAwaiting = true }: { requireAwaiting?: boolean } = {},
): Promise<ManualUploadContext | ManualContextError> {
  if (!UUID_PATTERN.test(jobId) || !UUID_PATTERN.test(sceneId)) {
    return { error: "Job atau scene tidak ditemukan.", status: 404 };
  }
  const { data: job, error: jobError } = await supabase
    .from("video_jobs")
    .select("id, production_mode, status")
    .eq("id", jobId)
    .maybeSingle();
  if (jobError) {
    return { error: `Gagal membaca job: ${jobError.message}`, status: 500 };
  }
  if (!job) {
    return { error: "Job tidak ditemukan.", status: 404 };
  }
  const jobRow = job as unknown as ManualUploadJob;
  if (jobRow.production_mode !== "manual_clips") {
    return { error: "Job ini bukan mode klip manual.", status: 400 };
  }
  if (requireAwaiting && jobRow.status !== "awaiting_manual_assets") {
    return {
      error: "Job tidak sedang menunggu unggahan klip. Muat ulang halaman.",
      status: 409,
    };
  }
  const { data: scene, error: sceneError } = await supabase
    .from("video_scenes")
    .select("id, job_id, scene_order, asset_id, manual_asset_status")
    .eq("id", sceneId)
    .eq("job_id", jobId)
    .maybeSingle();
  if (sceneError) {
    return { error: `Gagal membaca scene: ${sceneError.message}`, status: 500 };
  }
  if (!scene) {
    return { error: "Scene tidak ditemukan pada job ini.", status: 404 };
  }
  return { job: jobRow, scene: scene as unknown as ManualUploadScene };
}
