import { randomUUID } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

import { NextResponse, type NextRequest } from "next/server";

import { requireAdminApi } from "@/lib/api-auth";
import {
  getLocalMediaDir,
  getR2Config,
  presignR2PutUrl,
  resolveLocalMediaPath,
} from "@/lib/media-storage";
import { loadManualUploadContext } from "@/lib/manual-clip-server";
import {
  MANUAL_CLIP_MIME,
  fileExtension,
  getManualClipSettings,
  isManualClipKeyForScene,
  manualClipStorageKey,
} from "@/lib/manual-clips";

function textResponse(message: string, status: number): Response {
  return new Response(message, {
    status,
    headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "private, no-store" },
  });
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
  const filename = typeof body.filename === "string" ? body.filename.trim() : "";
  const size = Number(body.size);
  const contentType = typeof body.contentType === "string" ? body.contentType : "";

  const settings = await getManualClipSettings(auth.supabase);
  const extension = fileExtension(filename);
  if (!settings.allowedExtensions.includes(extension)) {
    return textResponse(
      `Format .${extension || "?"} tidak didukung. Gunakan ${settings.allowedExtensions
        .map((item) => `.${item}`)
        .join(", ")}.`,
      400,
    );
  }
  if (!Number.isFinite(size) || size <= 0) {
    return textResponse("Ukuran file tidak valid.", 400);
  }
  const maxBytes = settings.maxSizeMb * 1024 * 1024;
  if (size > maxBytes) {
    return textResponse(
      `Ukuran ${(size / (1024 * 1024)).toFixed(1)} MB melebihi batas ${settings.maxSizeMb} MB.`,
      400,
    );
  }

  const key = manualClipStorageKey(
    id,
    context.scene.scene_order,
    extension,
    randomUUID().slice(0, 8),
  );
  const headers = {
    "Content-Type": contentType || MANUAL_CLIP_MIME[extension] || "application/octet-stream",
  };

  const r2 = getR2Config();
  if (r2) {
    const uploadUrl = presignR2PutUrl(r2, key, { expiresInSeconds: 3600 });
    return NextResponse.json({ mode: "r2", key, uploadUrl, headers });
  }

  const localRoot = getLocalMediaDir();
  if (!localRoot) {
    return textResponse(
      "Penyimpanan media belum dikonfigurasi. Isi R2_* di server, atau LOCAL_MEDIA_DIR untuk pengembangan lokal.",
      503,
    );
  }
  return NextResponse.json({
    mode: "local",
    key,
    uploadUrl: `/api/jobs/${id}/scenes/${sceneId}/clip?key=${encodeURIComponent(key)}`,
    headers,
  });
}

export async function PUT(
  request: NextRequest,
  { params }: { params: Promise<{ id: string; sceneId: string }> },
) {
  const auth = await requireAdminApi();
  if (!auth.ok) {
    return textResponse(auth.message, auth.status);
  }
  if (getR2Config()) {
    return textResponse("Upload langsung ke R2 tidak lewat route ini.", 400);
  }
  const { id, sceneId } = await params;
  const context = await loadManualUploadContext(auth.supabase, id, sceneId);
  if ("error" in context) {
    return textResponse(context.error, context.status);
  }
  const localRoot = getLocalMediaDir();
  if (!localRoot) {
    return textResponse(
      "Penyimpanan lokal belum dikonfigurasi (LOCAL_MEDIA_DIR).",
      503,
    );
  }
  const key = request.nextUrl.searchParams.get("key") ?? "";
  if (!isManualClipKeyForScene(key, id, context.scene.scene_order)) {
    return textResponse("Kunci penyimpanan tidak sesuai job dan scene.", 400);
  }
  const target = resolveLocalMediaPath(localRoot, key);
  if (!target) {
    return textResponse("Kunci penyimpanan media tidak valid.", 400);
  }

  const settings = await getManualClipSettings(auth.supabase);
  const maxBytes = settings.maxSizeMb * 1024 * 1024;
  const declared = Number(request.headers.get("content-length") ?? 0);
  if (declared > maxBytes) {
    return textResponse(`Ukuran file melebihi batas ${settings.maxSizeMb} MB.`, 413);
  }
  const data = Buffer.from(await request.arrayBuffer());
  if (data.byteLength === 0) {
    return textResponse("File kosong.", 400);
  }
  if (data.byteLength > maxBytes) {
    return textResponse(`Ukuran file melebihi batas ${settings.maxSizeMb} MB.`, 413);
  }

  await mkdir(path.dirname(target), { recursive: true });
  await writeFile(target, data);
  return new Response(null, { status: 204 });
}

