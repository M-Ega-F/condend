import type { SupabaseClient } from "@supabase/supabase-js";

export type ManualClipSettings = {
  maxSizeMb: number;
  allowedExtensions: string[];
  minWidth: number;
  minHeight: number;
  aspectTolerance: number;
  durationTolerance: number;
  deadlineDays: number;
  keepAudioDefault: boolean;
};

export const DEFAULT_MANUAL_CLIP_SETTINGS: ManualClipSettings = {
  maxSizeMb: 200,
  allowedExtensions: ["mp4", "mov", "webm"],
  minWidth: 1080,
  minHeight: 1920,
  aspectTolerance: 0.05,
  durationTolerance: 0.15,
  deadlineDays: 7,
  keepAudioDefault: false,
};

export const MANUAL_CLIP_MIME: Record<string, string> = {
  mp4: "video/mp4",
  mov: "video/quicktime",
  webm: "video/webm",
};

function positiveNumber(value: unknown, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

export async function getManualClipSettings(
  supabase: SupabaseClient,
): Promise<ManualClipSettings> {
  const { data } = await supabase
    .from("app_settings")
    .select("value")
    .eq("key", "manual_clips")
    .maybeSingle();
  const value = (data as { value?: unknown } | null)?.value;
  if (!value || typeof value !== "object") {
    return DEFAULT_MANUAL_CLIP_SETTINGS;
  }
  const raw = value as Record<string, unknown>;
  const extensions = Array.isArray(raw.allowed_extensions)
    ? raw.allowed_extensions.filter(
        (item): item is string => typeof item === "string" && item.trim() !== "",
      )
    : DEFAULT_MANUAL_CLIP_SETTINGS.allowedExtensions;
  return {
    maxSizeMb: positiveNumber(raw.max_size_mb, DEFAULT_MANUAL_CLIP_SETTINGS.maxSizeMb),
    allowedExtensions:
      extensions.length > 0
        ? extensions.map((item) => item.trim().toLowerCase())
        : DEFAULT_MANUAL_CLIP_SETTINGS.allowedExtensions,
    minWidth: positiveNumber(raw.min_width, DEFAULT_MANUAL_CLIP_SETTINGS.minWidth),
    minHeight: positiveNumber(raw.min_height, DEFAULT_MANUAL_CLIP_SETTINGS.minHeight),
    aspectTolerance: positiveNumber(
      raw.aspect_tolerance,
      DEFAULT_MANUAL_CLIP_SETTINGS.aspectTolerance,
    ),
    durationTolerance: positiveNumber(
      raw.duration_tolerance,
      DEFAULT_MANUAL_CLIP_SETTINGS.durationTolerance,
    ),
    deadlineDays: Number(raw.deadline_days) >= 0 ? Number(raw.deadline_days) : 7,
    keepAudioDefault: raw.keep_audio_default === true,
  };
}

export function fileExtension(filename: string): string {
  const match = /\.([a-z0-9]{1,5})$/i.exec(filename.trim());
  return match ? match[1].toLowerCase() : "";
}

export function manualClipStorageKey(
  jobId: string,
  sceneOrder: number,
  extension: string,
  uniqueId: string,
): string {
  return `jobs/${jobId}/manual/scene-${String(sceneOrder).padStart(2, "0")}-${uniqueId}.${extension}`;
}

export function isManualClipKeyForScene(
  key: string,
  jobId: string,
  sceneOrder: number,
): boolean {
  const prefix = `jobs/${jobId}/manual/scene-${String(sceneOrder).padStart(2, "0")}-`;
  return key.startsWith(prefix);
}
