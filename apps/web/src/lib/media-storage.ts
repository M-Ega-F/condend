import { createHash, createHmac } from "node:crypto";
import { createReadStream, statSync } from "node:fs";
import { unlink } from "node:fs/promises";
import path from "node:path";
import { Readable } from "node:stream";

export type R2Config = {
  accountId: string;
  accessKeyId: string;
  secretAccessKey: string;
  bucketName: string;
};

export type PresignMethod = "GET" | "HEAD" | "PUT" | "DELETE";

export type PresignOptions = {
  expiresInSeconds?: number;
  now?: Date;
  responseContentDisposition?: string;
  responseContentType?: string;
  method?: PresignMethod;
};

const MAX_PRESIGN_SECONDS = 7 * 24 * 3600;

function readEnv(name: string): string {
  return (process.env[name] ?? "").trim();
}

export function getR2Config(): R2Config | null {
  const accountId = readEnv("R2_ACCOUNT_ID");
  const accessKeyId = readEnv("R2_ACCESS_KEY_ID");
  const secretAccessKey = readEnv("R2_SECRET_ACCESS_KEY");
  const bucketName = readEnv("R2_BUCKET_NAME");
  if (!accountId || !accessKeyId || !secretAccessKey || !bucketName) {
    return null;
  }
  return { accountId, accessKeyId, secretAccessKey, bucketName };
}

export function getLocalMediaDir(): string | null {
  const value = readEnv("LOCAL_MEDIA_DIR");
  return value || null;
}

export function normalizeStorageKey(key: string): string | null {
  const cleaned = key.replaceAll("\\", "/").trim();
  const parts = cleaned.split("/").filter((part) => part !== "" && part !== ".");
  if (parts.length === 0 || parts.some((part) => part === "..")) {
    return null;
  }
  return parts.join("/");
}

function rfc3986Encode(value: string): string {
  return encodeURIComponent(value).replace(
    /[!'()*]/g,
    (char) => `%${char.charCodeAt(0).toString(16).toUpperCase()}`,
  );
}

function encodeKeyPath(key: string): string {
  return key.split("/").map(rfc3986Encode).join("/");
}

function sha256Hex(value: string): string {
  return createHash("sha256").update(value, "utf8").digest("hex");
}

function hmac(key: string | Buffer, value: string): Buffer {
  return createHmac("sha256", key).update(value, "utf8").digest();
}

function amzDateParts(now: Date): { amzDate: string; dateStamp: string } {
  const amzDate = now.toISOString().replace(/[:-]|\.\d{3}/g, "");
  return { amzDate, dateStamp: amzDate.slice(0, 8) };
}

export function presignR2Url(
  config: R2Config,
  rawKey: string,
  options: PresignOptions = {},
): string {
  const key = normalizeStorageKey(rawKey);
  if (!key) {
    throw new Error(`Invalid storage key: ${rawKey}`);
  }
  const method = options.method ?? "GET";
  const expires = Math.min(
    Math.max(1, Math.floor(options.expiresInSeconds ?? 300)),
    MAX_PRESIGN_SECONDS,
  );
  const now = options.now ?? new Date();
  const { amzDate, dateStamp } = amzDateParts(now);
  const host = `${config.accountId}.r2.cloudflarestorage.com`;
  const region = "auto";
  const scope = `${dateStamp}/${region}/s3/aws4_request`;

  const params: [string, string][] = [
    ["X-Amz-Algorithm", "AWS4-HMAC-SHA256"],
    ["X-Amz-Credential", `${config.accessKeyId}/${scope}`],
    ["X-Amz-Date", amzDate],
    ["X-Amz-Expires", String(expires)],
    ["X-Amz-SignedHeaders", "host"],
  ];
  if (options.responseContentDisposition) {
    params.push(["response-content-disposition", options.responseContentDisposition]);
  }
  if (options.responseContentType) {
    params.push(["response-content-type", options.responseContentType]);
  }
  const encodedParams = params
    .map(([name, value]) => [rfc3986Encode(name), rfc3986Encode(value)] as const)
    .sort(([left], [right]) => (left < right ? -1 : left > right ? 1 : 0));
  const canonicalQuery = encodedParams.map(([name, value]) => `${name}=${value}`).join("&");

  const encodedBucket = rfc3986Encode(config.bucketName);
  const canonicalUri = `/${encodedBucket}/${encodeKeyPath(key)}`;
  const canonicalRequest = [
    method,
    canonicalUri,
    canonicalQuery,
    `host:${host}\n`,
    "host",
    "UNSIGNED-PAYLOAD",
  ].join("\n");
  const stringToSign = [
    "AWS4-HMAC-SHA256",
    amzDate,
    scope,
    sha256Hex(canonicalRequest),
  ].join("\n");

  const kDate = hmac(`AWS4${config.secretAccessKey}`, dateStamp);
  const kRegion = hmac(kDate, region);
  const kService = hmac(kRegion, "s3");
  const kSigning = hmac(kService, "aws4_request");
  const signature = createHmac("sha256", kSigning).update(stringToSign, "utf8").digest("hex");

  return `https://${host}${canonicalUri}?${canonicalQuery}&X-Amz-Signature=${signature}`;
}

export function presignR2GetUrl(
  config: R2Config,
  rawKey: string,
  options: PresignOptions = {},
): string {
  return presignR2Url(config, rawKey, { ...options, method: "GET" });
}

export function presignR2PutUrl(
  config: R2Config,
  rawKey: string,
  options: PresignOptions = {},
): string {
  return presignR2Url(config, rawKey, { ...options, method: "PUT" });
}

export function presignR2DeleteUrl(
  config: R2Config,
  rawKey: string,
  options: PresignOptions = {},
): string {
  return presignR2Url(config, rawKey, { ...options, method: "DELETE" });
}

export function resolveLocalMediaPath(rootDir: string, rawKey: string): string | null {
  const key = normalizeStorageKey(rawKey);
  if (!key) {
    return null;
  }
  const root = path.resolve(rootDir);
  const candidate = path.resolve(root, ...key.split("/"));
  if (candidate !== root && !candidate.startsWith(root + path.sep)) {
    return null;
  }
  return candidate;
}

export function contentTypeForKey(key: string): string {
  const extension = path.extname(key).toLowerCase();
  const mapping: Record<string, string> = {
    ".mp4": "video/mp4",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".srt": "application/x-subrip; charset=utf-8",
    ".vtt": "text/vtt; charset=utf-8",
    ".ass": "text/x-ssa; charset=utf-8",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
  };
  return mapping[extension] ?? "application/octet-stream";
}

export type ByteRange = { start: number; end: number };

export function parseByteRange(
  header: string | null,
  total: number,
): ByteRange | "invalid" | null {
  if (!header) {
    return null;
  }
  const match = /^bytes=(\d*)-(\d*)$/.exec(header.trim());
  if (!match || total <= 0) {
    return "invalid";
  }
  const [, rawStart, rawEnd] = match;
  if (!rawStart && !rawEnd) {
    return "invalid";
  }
  if (!rawStart) {
    const suffix = Number(rawEnd);
    if (!Number.isFinite(suffix) || suffix <= 0) {
      return "invalid";
    }
    return { start: Math.max(0, total - suffix), end: total - 1 };
  }
  const start = Number(rawStart);
  const end = rawEnd ? Number(rawEnd) : total - 1;
  if (!Number.isFinite(start) || !Number.isFinite(end) || start > end || start >= total) {
    return "invalid";
  }
  return { start, end: Math.min(end, total - 1) };
}

export function localFileResponse(
  filePath: string,
  request: Request,
  options: { downloadName?: string } = {},
): Response {
  let stats;
  try {
    stats = statSync(filePath);
  } catch {
    return new Response("File media tidak ditemukan di penyimpanan lokal.", { status: 404 });
  }
  if (!stats.isFile()) {
    return new Response("File media tidak ditemukan di penyimpanan lokal.", { status: 404 });
  }

  const total = stats.size;
  const contentType = contentTypeForKey(filePath);
  const baseHeaders: Record<string, string> = {
    "Accept-Ranges": "bytes",
    "Content-Type": contentType,
    "Cache-Control": "private, no-store",
  };
  if (options.downloadName) {
    baseHeaders["Content-Disposition"] = `attachment; filename="${options.downloadName}"`;
  }

  const range = parseByteRange(request.headers.get("range"), total);
  if (range === "invalid") {
    return new Response(null, {
      status: 416,
      headers: { ...baseHeaders, "Content-Range": `bytes */${total}` },
    });
  }
  const start = range ? range.start : 0;
  const end = range ? range.end : total - 1;
  const length = total === 0 ? 0 : end - start + 1;
  let body: BodyInit | null = null;
  if (total > 0) {
    const fileStream = createReadStream(filePath, { start, end });
    // A media element opens several range requests and aborts most of them.
    // Destroy the file stream when the client goes away so the adapter never
    // enqueues into a closed controller.
    request.signal.addEventListener("abort", () => fileStream.destroy(), { once: true });
    body = Readable.toWeb(fileStream) as unknown as BodyInit;
  }
  const headers: Record<string, string> = {
    ...baseHeaders,
    "Content-Length": String(length),
  };
  if (range) {
    headers["Content-Range"] = `bytes ${start}-${end}/${total}`;
  }
  return new Response(body, { status: range ? 206 : 200, headers });
}

export async function deleteMediaObject(rawKey: string): Promise<void> {
  const key = normalizeStorageKey(rawKey);
  if (!key) {
    throw new Error(`Kunci media tidak valid: ${rawKey}`);
  }
  const r2 = getR2Config();
  if (r2) {
    const url = presignR2DeleteUrl(r2, key, { expiresInSeconds: 300 });
    const response = await fetch(url, { method: "DELETE" });
    if (!response.ok && response.status !== 404) {
      throw new Error(`Gagal menghapus objek R2 (${response.status}).`);
    }
    return;
  }
  const rootDir = getLocalMediaDir();
  if (!rootDir) {
    throw new Error("Penyimpanan media belum dikonfigurasi (R2 atau LOCAL_MEDIA_DIR).");
  }
  const filePath = resolveLocalMediaPath(rootDir, key);
  if (!filePath) {
    throw new Error("Kunci media berada di luar folder penyimpanan lokal.");
  }
  try {
    await unlink(filePath);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") {
      throw error;
    }
  }
}
