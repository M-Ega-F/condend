import { rm } from "node:fs/promises";

import { NextResponse, type NextRequest } from "next/server";
import { revalidatePath } from "next/cache";

import { requireAdminApi } from "@/lib/api-auth";
import {
  getLocalMediaDir,
  getR2Config,
  presignR2DeleteUrl,
  resolveLocalMediaPath,
} from "@/lib/media-storage";
import { loadManualUploadContext } from "@/lib/manual-clip-server";
import { isManualClipKeyForScene } from "@/lib/manual-clips";

function textResponse(message: string, status: number): Response {
  return new Response(message, {
    status,
    headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "private, no-store" },
  });
}

async function deleteStoredObject(key: string): Promise<void> {
  try {
    const r2 = getR2Config();
    if (r2) {
      const url = presignR2DeleteUrl(r2, key, { expiresInSeconds: 60 });
      await fetch(url, { method: "DELETE" });
      return;
    }
    const root = getLocalMediaDir();
    if (!root) {
      return;
    }
    const target = resolveLocalMediaPath(root, key);
    if (target) {
      await rm(target, { force: true });
    }
  } catch {
    // Best effort: the media_assets row is the source of truth. Orphan
    // objects are cleaned up by the retention sweep in Phase 6.
  }
}

export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ id: string; sceneId: string }> },
) {
  const auth = await requireAdminApi();
  if (!auth.ok) {
    return textResponse(auth.message, auth.status);
  }
  const { id, sceneId } = await params;
  const context = await loadManualUploadContext(auth.supabase, id, sceneId);
  if ("error" in context) {
    return textResponse(context.error, context.status);
  }

  let body: Record<string, unknown> = {};
  try {
    body = (await request.json()) as Record<string, unknown>;
  } catch {
    return textResponse("Body JSON tidak valid.", 400);
  }
  const key = typeof body.key === "string" ? body.key.trim() : "";
  const filename = typeof body.filename === "string" ? body.filename.trim() : "";
  const mime = typeof body.mime === "string" ? body.mime : "video/mp4";
  const size = Number(body.size);

  if (!isManualClipKeyForScene(key, id, context.scene.scene_order)) {
    return textResponse("Kunci penyimpanan tidak sesuai job dan scene.", 400);
  }
  if (!Number.isFinite(size) || size <= 0) {
    return textResponse("Ukuran file tidak valid.", 400);
  }

  if (context.scene.asset_id) {
    const { data: previous } = await auth.supabase
      .from("media_assets")
      .select("id, storage_key")
      .eq("id", context.scene.asset_id)
      .maybeSingle();
    if (previous) {
      const previousRow = previous as unknown as { id: string; storage_key: string };
      await auth.supabase.from("media_assets").delete().eq("id", previousRow.id);
      await deleteStoredObject(previousRow.storage_key);
    }
  }

  const { data: asset, error: insertError } = await auth.supabase
    .from("media_assets")
    .insert({
      job_id: id,
      scene_id: sceneId,
      type: "manual_clip",
      source: "manual_upload",
      storage_key: key,
      mime_type: mime,
      size_bytes: size,
      provider: "manual",
      status: "ready",
      metadata: {
        original_filename: filename,
        uploaded_at: new Date().toISOString(),
        audio_policy: "discard",
      },
    })
    .select("id")
    .single();
  if (insertError) {
    return textResponse(`Gagal mencatat aset klip: ${insertError.message}`, 500);
  }

  const { error: sceneError } = await auth.supabase
    .from("video_scenes")
    .update({
      asset_id: (asset as unknown as { id: string }).id,
      manual_asset_status: "uploaded",
      manual_asset_error: null,
    })
    .eq("id", sceneId)
    .eq("job_id", id);
  if (sceneError) {
    return textResponse(`Gagal memperbarui scene: ${sceneError.message}`, 500);
  }

  const { data: scenes, error: scenesError } = await auth.supabase
    .from("video_scenes")
    .select("id, asset_id, manual_asset_status")
    .eq("job_id", id);
  if (scenesError) {
    return textResponse(`Gagal membaca status scene: ${scenesError.message}`, 500);
  }
  const rows = (scenes ?? []) as unknown as {
    asset_id: string | null;
    manual_asset_status: string;
  }[];
  const allUploaded =
    rows.length > 0 &&
    rows.every(
      (row) =>
        row.asset_id !== null && ["uploaded", "validated"].includes(row.manual_asset_status),
    );

  let finalized = false;
  let finalizeMessage: string | null = null;
  if (allUploaded) {
    const { data: finalizedData, error: finalizeError } = await auth.supabase.rpc(
      "finalize_manual_assets",
      { p_job_id: id },
    );
    if (finalizeError) {
      finalizeMessage = finalizeError.message;
    } else {
      const result = finalizedData as { ok?: boolean; reason?: string } | null;
      finalized = result?.ok === true;
      if (!finalized && result?.reason) {
        finalizeMessage = result.reason;
      }
    }
  }

  revalidatePath(`/antrean/${id}`);
  revalidatePath("/antrean");
  revalidatePath("/");

  return NextResponse.json({
    ok: true,
    allUploaded,
    finalized,
    finalizeMessage,
  });
}
