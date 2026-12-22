import type { NextRequest } from "next/server";

import { requireAdminApi } from "@/lib/api-auth";
import { UUID_PATTERN } from "@/lib/manual-clip-server";

type JoinedArticle = { title?: unknown; canonical_url?: unknown };

function joinedArticle(raw: unknown): { title: string | null; url: string | null } {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (value && typeof value === "object") {
    const record = value as JoinedArticle;
    return {
      title: typeof record.title === "string" ? record.title : null,
      url: typeof record.canonical_url === "string" ? record.canonical_url : null,
    };
  }
  return { title: null, url: null };
}

function textResponse(message: string, status: number): Response {
  return new Response(message, {
    status,
    headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "private, no-store" },
  });
}

export async function GET(
  _request: NextRequest,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const auth = await requireAdminApi();
  if (!auth.ok) {
    return textResponse(auth.message, auth.status);
  }
  if (!UUID_PATTERN.test(id)) {
    return textResponse("Job tidak ditemukan.", 404);
  }

  const { data: job, error: jobError } = await auth.supabase
    .from("video_jobs")
    .select("id, production_mode, status, article_id, articles(title, canonical_url)")
    .eq("id", id)
    .maybeSingle();
  if (jobError) {
    return textResponse(`Gagal membaca job: ${jobError.message}`, 500);
  }
  if (!job) {
    return textResponse("Job tidak ditemukan.", 404);
  }
  const jobRow = job as unknown as {
    id: string;
    production_mode: string;
    status: string;
    article_id: string;
    articles?: unknown;
  };
  if (jobRow.production_mode !== "manual_clips") {
    return textResponse("Job ini bukan mode klip manual.", 400);
  }

  const { data: scenes, error: scenesError } = await auth.supabase
    .from("video_scenes")
    .select(
      "scene_order, duration_seconds, visual_type, visual_prompt, negative_prompt, motion_preset, transition, prompt_pack, narration, subtitle_text",
    )
    .eq("job_id", id)
    .order("scene_order");
  if (scenesError) {
    return textResponse(`Gagal membaca scene: ${scenesError.message}`, 500);
  }

  const article = joinedArticle(jobRow.articles);
  const payload = {
    job_id: jobRow.id,
    job_status: jobRow.status,
    production_mode: jobRow.production_mode,
    article,
    exported_at: new Date().toISOString(),
    spec: {
      aspect_ratio: "9:16",
      resolution: "1080x1920",
      fps: 30,
      formats: ["mp4", "mov", "webm"],
    },
    scenes: (scenes ?? []).map((scene) => {
      const row = scene as unknown as Record<string, unknown>;
      return {
        scene_order: row.scene_order,
        duration_seconds: row.duration_seconds,
        visual_type: row.visual_type,
        narration: row.narration,
        subtitle_text: row.subtitle_text,
        visual_prompt: row.visual_prompt,
        negative_prompt: row.negative_prompt,
        motion_preset: row.motion_preset,
        transition: row.transition,
        prompt_pack: row.prompt_pack ?? {},
      };
    }),
  };

  return new Response(JSON.stringify(payload, null, 2), {
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Content-Disposition": `attachment; filename="prompt-pack-${id.slice(0, 8)}.json"`,
      "Cache-Control": "private, no-store",
    },
  });
}
