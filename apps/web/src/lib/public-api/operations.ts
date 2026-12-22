import * as actions from "@/lib/dashboard-operations";
import type { Scope } from "./catalog";
import type { AdminContext } from "@/lib/auth";

type Field = { name: string; type?: "number" | "boolean"; required?: boolean };
export type Operation = {
  method: "POST" | "PATCH" | "DELETE";
  path: string;
  scope: Scope;
  description: string;
  fields: Field[];
  run: (ctx: AdminContext, form: FormData) => Promise<unknown>;
};
const required = (name: string): Field => ({ name, required: true });
const optional = (name: string): Field => ({ name });
const number = (name: string): Field => ({ name, type: "number", required: true });
const bool = (name: string): Field => ({ name, type: "boolean", required: true });
const simple = (fn: (ctx: AdminContext, form: FormData) => Promise<unknown>) => fn;
const state = (fn: (ctx: AdminContext, prev: { ok: boolean; message: string }, form: FormData) =>
  Promise<unknown>) => (ctx: AdminContext, form: FormData) => fn(ctx, { ok: false, message: "" }, form);

// Path parameters are copied into the form under their parameter names.
export const operations: Operation[] = [
  { method: "POST", path: "/sources", scope: "sources:write", description: "Tambah sumber RSS",
    fields: [required("name"), required("feed_url"), optional("website_url"), optional("category"), optional("language")], run: state(actions.addSourceAction) },
  { method: "PATCH", path: "/sources/{id}", scope: "sources:write", description: "Aktifkan atau nonaktifkan sumber",
    fields: [bool("enabled")], run: simple(actions.toggleSourceAction) },
  { method: "DELETE", path: "/sources/{id}", scope: "sources:write", description: "Hapus sumber",
    fields: [], run: simple(actions.deleteSourceAction) },
  { method: "POST", path: "/ingestion/poll", scope: "ingestion:write", description: "Antrekan pengambilan RSS",
    fields: [optional("source_id")], run: state(actions.pollSourceAction) },
  { method: "POST", path: "/ingestion/import", scope: "ingestion:write", description: "Antrekan impor historis",
    fields: [optional("source_id"), required("range_from"), required("range_to")], run: state(actions.queueImportAction) },
  { method: "POST", path: "/jobs", scope: "jobs:write", description: "Antrekan produksi artikel",
    fields: [required("article_id")], run: simple(actions.enqueueJobAction) },
  { method: "POST", path: "/jobs/{job_id}/approve", scope: "scripts:review", description: "Setujui script",
    fields: [required("script_id")], run: simple(actions.approveContentAction) },
  { method: "POST", path: "/jobs/{job_id}/reject", scope: "scripts:review", description: "Tolak script",
    fields: [required("script_id")], run: simple(actions.rejectScriptAction) },
  { method: "POST", path: "/jobs/{job_id}/storyboard/regenerate", scope: "scenes:write", description: "Buat ulang storyboard",
    fields: [], run: simple(actions.regenerateStoryboardAction) },
  { method: "POST", path: "/jobs/{job_id}/regenerate", scope: "jobs:write", description: "Produksi ulang job",
    fields: [], run: simple(actions.regenerateVideoAction) },
  { method: "POST", path: "/jobs/{job_id}/retry", scope: "jobs:write", description: "Ulangi job",
    fields: [], run: simple(actions.retryJobAction) },
  { method: "POST", path: "/jobs/{job_id}/cancel", scope: "jobs:write", description: "Batalkan job",
    fields: [], run: simple(actions.cancelJobAction) },
  { method: "POST", path: "/jobs/{job_id}/finalize", scope: "scenes:write", description: "Selesaikan unggahan manual",
    fields: [], run: simple(actions.finalizeManualUploadAction) },
  { method: "DELETE", path: "/videos/{video_id}", scope: "videos:delete", description: "Hapus file video",
    fields: [], run: simple(actions.deleteVideoFileAction) },
  { method: "POST", path: "/settings/kill-switch", scope: "settings:write", description: "Atur penghentian produksi",
    fields: [bool("next")], run: simple(actions.toggleKillSwitchAction) },
  { method: "POST", path: "/settings/quotas", scope: "settings:write", description: "Atur kuota",
    fields: ["daily_video_cap", "gemini_daily_request_limit", "workers_ai_daily_image_limit",
      "tts_daily_character_limit", "r2_max_storage_gb"].map(number), run: state(actions.saveQuotaAction) },
  { method: "POST", path: "/settings/ai", scope: "settings:write", description: "Atur AI dan persetujuan",
    fields: [required("text_model"), required("prompt_version"), required("image_provider"),
      required("language"), required("tone"), bool("auto_approve")], run: state(actions.saveAiSettingsAction) },
  { method: "POST", path: "/settings/automation", scope: "settings:write", description: "Atur WhatsApp dan retensi R2",
    fields: [bool("whatsapp_enabled"), optional("whatsapp_numbers"), bool("r2_auto_delete")], run: state(actions.saveAutomationSettingsAction) },
  { method: "POST", path: "/settings/video", scope: "settings:write", description: "Atur produksi video",
    fields: ["duration_min_seconds", "duration_max_seconds", "scenes_min", "scenes_max",
      "retention_days"].map(number).concat([required("default_production_mode")]), run: state(actions.saveVideoSettingsAction) },
];

export type Resource = { table: string; columns: string; scope: Scope; order: string; parent?: string };
export const resources: Record<string, Resource> = {
  sources: { table: "rss_sources", columns: "id,name,feed_url,website_url,category,language,enabled,health_status,last_synced_at,created_at", scope: "sources:read", order: "created_at" },
  ingestion: { table: "ingestion_runs", columns: "id,source_id,trigger,status,range_from,range_to,items_found,items_imported,items_failed,created_at,finished_at", scope: "ingestion:read", order: "created_at" },
  articles: { table: "articles", columns: "id,source_id,title,canonical_url,published_at,status,extraction_status,description,full_content,discovered_at", scope: "articles:read", order: "discovered_at" },
  analyses: { table: "article_analysis", columns: "id,article_id,model,prompt_version,topic,summary,main_facts,entities,story_angle,quality_score,eligibility_score,eligibility_status,created_at", scope: "articles:read", order: "created_at" },
  scripts: { table: "video_scripts", columns: "id,article_id,job_id,version,language,tone,full_text,status,approved_at,created_at,updated_at", scope: "scripts:read", order: "created_at" },
  jobs: { table: "video_jobs", columns: "id,article_id,script_id,production_mode,status,current_stage,progress,retry_count,max_retries,last_error,created_at,updated_at,completed_at", scope: "jobs:read", order: "created_at" },
  scenes: { table: "video_scenes", columns: "id,job_id,scene_order,duration_seconds,narration,subtitle_text,visual_type,visual_prompt,negative_prompt,motion_preset,transition,prompt_pack,generation_status,manual_asset_status", scope: "scenes:read", order: "scene_order", parent: "job_id" },
  assets: { table: "media_assets", columns: "id,job_id,scene_id,type,source,mime_type,size_bytes,width,height,duration_seconds,provider,status,created_at", scope: "scenes:read", order: "created_at", parent: "job_id" },
  videos: { table: "generated_videos", columns: "id,job_id,article_id,duration_seconds,width,height,fps,file_size_bytes,qc_status,published_at,publish_target,deleted_at,created_at", scope: "videos:read", order: "created_at" },
  logs: { table: "workflow_logs", columns: "id,job_id,article_id,stage,level,message,provider,duration_ms,created_at", scope: "logs:read", order: "created_at" },
  usage: { table: "provider_usage", columns: "id,provider,usage_type,units,unit_label,estimated_cost_usd,job_id,recorded_at", scope: "usage:read", order: "recorded_at" },
};
