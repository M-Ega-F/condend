import { NextResponse, type NextRequest } from "next/server";

import { requireAdminApi } from "@/lib/api-auth";
import {
  getLocalMediaDir,
  getR2Config,
  localFileResponse,
  presignR2GetUrl,
  resolveLocalMediaPath,
} from "@/lib/media-storage";

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const KIND_CONFIG = {
  file: { field: "storage_key", extension: ".mp4" },
  thumbnail: { field: "thumbnail_key", extension: ".jpg" },
  subtitle: { field: "subtitle_key", extension: ".srt" },
} as const;

type VideoKind = keyof typeof KIND_CONFIG;

type VideoRow = {
  id: string;
  job_id: string;
  storage_key: string | null;
  thumbnail_key: string | null;
  subtitle_key: string | null;
  deleted_at: string | null;
};

function textResponse(message: string, status: number): Response {
  return new Response(message, {
    status,
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "Cache-Control": "private, no-store",
    },
  });
}

function isVideoKind(value: string): value is VideoKind {
  return value === "file" || value === "thumbnail" || value === "subtitle";
}

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ id: string; kind: string }> },
) {
  const { id, kind } = await params;
  const auth = await requireAdminApi();
  if (!auth.ok) {
    return textResponse(auth.message, auth.status);
  }
  if (!UUID_PATTERN.test(id) || !isVideoKind(kind)) {
    return textResponse("Video tidak ditemukan.", 404);
  }

  const { data, error } = await auth.supabase
    .from("generated_videos")
    .select("id, job_id, storage_key, thumbnail_key, subtitle_key, deleted_at")
    .eq("id", id)
    .maybeSingle();
  if (error) {
    return textResponse(`Gagal membaca data video: ${error.message}`, 500);
  }
  if (!data) {
    return textResponse("Video tidak ditemukan.", 404);
  }
  const video = data as unknown as VideoRow;
  if (video.deleted_at && kind !== "thumbnail") {
    return textResponse(
      "File video sudah dihapus dari penyimpanan oleh kebijakan retensi. Metadata tetap tersimpan di library.",
      410,
    );
  }

  const config = KIND_CONFIG[kind];
  const key = video[config.field];
  if (!key) {
    return textResponse("File media belum tersedia untuk video ini.", 404);
  }

  const shouldDownload = kind !== "thumbnail" && request.nextUrl.searchParams.get("download") === "1";
  const fileName = `condend-${video.job_id.slice(0, 8)}${config.extension}`;

  const r2 = getR2Config();
  if (r2) {
    try {
      const presigned = presignR2GetUrl(r2, key, {
        expiresInSeconds: 300,
        responseContentDisposition: shouldDownload
          ? `attachment; filename="${fileName}"`
          : undefined,
      });
      const redirect = NextResponse.redirect(presigned, 302);
      redirect.headers.set("Cache-Control", "private, no-store");
      return redirect;
    } catch (exc) {
      const message = exc instanceof Error ? exc.message : String(exc);
      return textResponse(`Gagal membuat tautan media: ${message}`, 500);
    }
  }

  const localRoot = getLocalMediaDir();
  if (!localRoot) {
    return textResponse(
      "Penyimpanan media belum dikonfigurasi. Isi kredensial R2_* di server, atau LOCAL_MEDIA_DIR untuk pengembangan lokal.",
      503,
    );
  }
  const localPath = resolveLocalMediaPath(localRoot, key);
  if (!localPath) {
    return textResponse("Kunci penyimpanan media tidak valid.", 400);
  }
  return localFileResponse(localPath, request, {
    downloadName: shouldDownload ? fileName : undefined,
  });
}
