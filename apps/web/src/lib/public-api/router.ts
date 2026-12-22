import { createHash, randomUUID } from "node:crypto";
import { getManualClipSettings, fileExtension, MANUAL_CLIP_MIME, manualClipStorageKey } from "@/lib/manual-clips";
import { loadManualUploadContext } from "@/lib/manual-clip-server";
import { deleteMediaObject, getR2Config, presignR2GetUrl, presignR2PutUrl, presignR2Url } from "@/lib/media-storage";
import { SETTING_KEYS } from "@/lib/queries";
import { authenticate, authenticatedRequest, failure, json, type ApiContext } from "./server";
import { operations, resources, type Operation } from "./operations";
import { makeForm, matchPath, readBody, UUID_PATTERN } from "./validation";

async function audit(ctx: ApiContext, request: Request, path: string, scope: string, status: number) {
  const { error } = await ctx.db.from("api_audit").insert({
    key_id: ctx.keyId, user_id: ctx.userId, permission: scope,
    method: request.method, path, status,
  });
  return !error;
}

async function createResource(ctx: ApiContext, path: string, form: FormData):
  Promise<{ id: string } | null> {
  const value = (name: string) => String(form.get(name) ?? "").trim();
  const validUrl = (raw: string) => {
    try {
      const url = new URL(raw);
      return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password
        ? url.toString() : null;
    } catch { return null; }
  };
  if (path === "/sources") {
    const feed = validUrl(value("feed_url")), website = value("website_url");
    if (!feed || !value("name") || (website && !validUrl(website))) throw new Error("invalid");
    const { data, error } = await ctx.db.from("rss_sources").insert({
      name: value("name"), feed_url: feed, website_url: website ? validUrl(website) : null,
      category: value("category") || null, language: value("language") === "en" ? "en" : "id",
    }).select("id").single();
    if (error || !data) throw new Error("insert");
    return { id: data.id };
  }
  if (path === "/jobs") {
    const articleId = value("article_id");
    const existing = await ctx.db.from("video_jobs").select("id").eq("article_id", articleId)
      .not("status", "in", "(completed,failed,cancelled)").limit(1).maybeSingle();
    if (existing.error) throw new Error("lookup");
    if (existing.data) return { id: existing.data.id };
    const { data, error } = await ctx.db.from("video_jobs").insert({ article_id: articleId }).select("id").single();
    if (error || !data) throw new Error("insert");
    return { id: data.id };
  }
  if (path === "/ingestion/poll" || path === "/ingestion/import") {
    const historical = path.endsWith("/import");
    const from = value("range_from"), to = value("range_to");
    const date = (s: string) => /^\d{4}-\d{2}-\d{2}$/.test(s) &&
      !Number.isNaN(Date.parse(s)) && new Date(s).toISOString().slice(0, 10) === s;
    if (historical && (!date(from) || !date(to) || from > to)) throw new Error("invalid");
    const { data, error } = await ctx.db.from("ingestion_runs").insert({
      source_id: value("source_id") || null, trigger: historical ? "historical" : "manual",
      status: "queued", requested_by: ctx.userId, ...(historical ? { range_from: from, range_to: to } : {}),
    }).select("id").single();
    if (error || !data) throw new Error("insert");
    return { id: data.id };
  }
  return null;
}

async function mutate(request: Request, path: string, op: Operation, params: Record<string, string>, ctx: ApiContext) {
  let body: Record<string, unknown>;
  try { body = await readBody(request); } catch { return failure(400, "invalid_body", "JSON tidak valid atau terlalu besar."); }
  const form = makeForm(op, params, body);
  if (!form) return failure(400, "invalid_input", "Field permintaan tidak valid.");
  const requestKey = request.headers.get("idempotency-key") ?? "";
  if (!/^[A-Za-z0-9._:-]{8,128}$/.test(requestKey)) {
    return failure(400, "idempotency_required", "Idempotency-Key 8–128 karakter diperlukan.");
  }
  const fingerprint = createHash("sha256").update(JSON.stringify([request.method, path, body])).digest("hex");
  const claim = await ctx.db.from("api_requests").insert({
    key_id: ctx.keyId, request_key: requestKey, fingerprint,
  });
  if (claim.error) {
    if (claim.error.code !== "23505") return failure(503, "unavailable", "Permintaan belum dapat dicatat.");
    const { data } = await ctx.db.from("api_requests").select("fingerprint,response_status,response_body")
      .eq("key_id", ctx.keyId).eq("request_key", requestKey).maybeSingle();
    if (!data || data.fingerprint !== fingerprint) return failure(409, "key_conflict", "Key telah digunakan untuk permintaan lain.");
    if (!data.response_status) return failure(409, "in_progress", "Permintaan sedang diproses atau perlu diperiksa admin.");
    return json(data.response_body, data.response_status);
  }
  if (!await audit(ctx, request, path, op.scope, 0)) {
    return failure(503, "unavailable", "Audit permintaan tidak tersedia.");
  }
  let status = 200;
  let result: Record<string, unknown> = { ok: true };
  try {
    const transition = /^\/jobs\/[^/]+\/(approve|reject|retry|cancel|finalize)$/.exec(path);
    if (request.method === "POST" && ["/sources", "/jobs", "/ingestion/poll", "/ingestion/import"].includes(path)) {
      result = { ok: true, ...await createResource(ctx, path, form) };
    } else if (transition) {
      const { data, error } = await ctx.db.rpc("api_job_transition", {
        p_job: params.job_id, p_action: transition[1], p_user: ctx.userId,
        p_script: form.get("script_id") || null,
      });
      if (error || !data?.ok) { status = 409; result = { error: { code: "invalid_state", message: "Status job atau script tidak sesuai." } }; }
    } else {
      const outcome = await op.run({ supabase: ctx.db, userId: ctx.userId, email: null }, form);
      if (outcome && typeof outcome === "object" && "ok" in outcome && outcome.ok === false) {
        status = 400; result = { error: { code: "invalid_input", message: "Operasi ditolak. Periksa data dan status." } };
      }
    }
  } catch {
    status = 409; result = { error: { code: "operation_failed", message: "Operasi gagal. Periksa status sebelum mencoba lagi." } };
  }
  // Keep the claim if persistence fails; retrying a possibly completed action would be unsafe.
  await ctx.db.from("api_requests").update({ response_status: status, response_body: result })
    .eq("key_id", ctx.keyId).eq("request_key", requestKey);
  await audit(ctx, request, path, op.scope, status);
  return json(result, status);
}

async function readResource(request: Request, path: string): Promise<Response | null> {
  const url = new URL(request.url);
  const pack = /^\/jobs\/([^/]+)\/prompt-pack$/.exec(path);
  if (pack && UUID_PATTERN.test(pack[1])) {
    const ctx = await authenticate(request, "scenes:read");
    if (ctx instanceof Response) return ctx;
    const job = await ctx.db.from("video_jobs").select("id,production_mode,status,article_id")
      .eq("id", pack[1]).maybeSingle();
    if (job.error) return failure(503, "unavailable", "Job tidak tersedia.");
    if (!job.data) return failure(404, "not_found", "Job tidak ditemukan.");
    if (job.data.production_mode !== "manual_clips") return failure(409, "invalid_state", "Job bukan mode klip manual.");
    const scenes = await ctx.db.from("video_scenes").select(resources.scenes.columns)
      .eq("job_id", pack[1]).order("scene_order");
    if (scenes.error) return failure(503, "unavailable", "Scene tidak tersedia.");
    return json({ data: { job_id: job.data.id, job_status: job.data.status,
      production_mode: job.data.production_mode, article_id: job.data.article_id,
      spec: { aspect_ratio: "9:16", resolution: "1080x1920", fps: 30, formats: ["mp4", "mov", "webm"] },
      scenes: scenes.data ?? [] } });
  }
  const related = /^\/(jobs|articles)\/([^/]+)\/(scripts|analysis)$/.exec(path);
  if (related && UUID_PATTERN.test(related[2]) &&
    (related[3] === "scripts" || related[1] === "articles")) {
    const resource = related[3] === "scripts" ? resources.scripts : resources.analyses;
    const ctx = await authenticate(request, resource.scope);
    if (ctx instanceof Response) return ctx;
    const column = related[1] === "jobs" ? "job_id" : "article_id";
    const { data, error } = await ctx.db.from(resource.table).select(resource.columns)
      .eq(column, related[2]).order("created_at", { ascending: false }).limit(100);
    return error ? failure(503, "unavailable", "Data tidak tersedia.") : json({ data });
  }
  if (path === "/settings") {
    const ctx = await authenticate(request, "settings:read");
    if (ctx instanceof Response) return ctx;
    const { data, error } = await ctx.db.from("app_settings").select("key,value,updated_at").in("key", [...SETTING_KEYS]);
    return error ? failure(503, "unavailable", "Data tidak tersedia.") : json({ data });
  }
  const media = /^\/videos\/([^/]+)\/files\/(file|thumbnail|subtitle)$/.exec(path);
  if (media && UUID_PATTERN.test(media[1])) {
    const ctx = await authenticate(request, "videos:read");
    if (ctx instanceof Response) return ctx;
    const { data, error } = await ctx.db.from("generated_videos")
      .select("storage_key,thumbnail_key,subtitle_key,deleted_at").eq("id", media[1]).maybeSingle();
    if (error) return failure(503, "unavailable", "Data tidak tersedia.");
    const field = { file: "storage_key", thumbnail: "thumbnail_key", subtitle: "subtitle_key" }[media[2]] as
      "storage_key" | "thumbnail_key" | "subtitle_key";
    if (!data?.[field] || (data.deleted_at && media[2] !== "thumbnail")) return failure(404, "not_found", "File tidak tersedia.");
    const config = getR2Config();
    if (!config) return failure(503, "unavailable", "R2 belum dikonfigurasi.");
    return json({ url: presignR2GetUrl(config, data[field], { expiresInSeconds: 300 }), expires_in: 300 });
  }
  const nested = /^\/jobs\/([^/]+)\/(scenes|assets)$/.exec(path);
  const parts = (nested ? `/${nested[2]}` : path).split("/").filter(Boolean);
  if (parts.length < 1 || parts.length > 2 || !Object.hasOwn(resources, parts[0])) return null;
  const resource = resources[parts[0]];
  if (parts[1] && (!UUID_PATTERN.test(parts[1]) || resource.parent)) return null;
  const parent = nested?.[1] ?? url.searchParams.get("job_id");
  if (resource.parent && (!parent || !UUID_PATTERN.test(parent))) {
    return failure(400, "invalid_input", "job_id diperlukan.");
  }
  const ctx = await authenticate(request, resource.scope);
  if (ctx instanceof Response) return ctx;
  let query = ctx.db.from(resource.table).select(resource.columns);
  if (resource.parent && parent) query = query.eq(resource.parent, parent);
  if (parts[1]) {
    const { data, error } = await query.eq("id", parts[1]).maybeSingle();
    if (error) return failure(503, "unavailable", "Data tidak tersedia.");
    return data ? json({ data }) : failure(404, "not_found", "Data tidak ditemukan.");
  }
  const limit = Number(url.searchParams.get("limit") ?? 50);
  const offset = Number(url.searchParams.get("offset") ?? 0);
  if (!Number.isInteger(limit) || limit < 1 || limit > 100 || !Number.isInteger(offset) || offset < 0 || offset > 1000000) {
    return failure(400, "invalid_pagination", "limit harus 1–100 dan offset harus nonnegatif.");
  }
  const { data, error } = await query.order(resource.order, { ascending: false })
    .order("id", { ascending: false }).range(offset, offset + limit - 1);
  return error ? failure(503, "unavailable", "Data tidak tersedia.") : json({ data, limit, offset });
}

async function upload(request: Request, path: string): Promise<Response | null> {
  const match = /^\/jobs\/([^/]+)\/scenes\/([^/]+)\/uploads(?:\/([^/]+)\/complete)?$/.exec(path);
  if (!match || request.method !== "POST" || !UUID_PATTERN.test(match[1]) ||
    !UUID_PATTERN.test(match[2]) || (match[3] && !UUID_PATTERN.test(match[3]))) return null;
  const ctx = await authenticate(request, "scenes:write");
  if (ctx instanceof Response) return ctx;
  const config = getR2Config();
  if (!config) return failure(503, "unavailable", "R2 belum dikonfigurasi.");
  const context = await loadManualUploadContext(ctx.db, match[1], match[2]);
  if ("error" in context) return failure(context.status, "invalid_job", context.error);
  if (match[3]) {
    const { data: ticket } = await ctx.db.from("api_uploads").select("storage_key,size_bytes,expires_at,mime,completed_at")
      .eq("id", match[3]).eq("key_id", ctx.keyId).eq("job_id", match[1]).eq("scene_id", match[2]).maybeSingle();
    if (!ticket || new Date(ticket.expires_at).getTime() <= Date.now()) return failure(404, "not_found", "Tiket unggah tidak tersedia.");
    if (ticket.completed_at) return json({ ok: true });
    const { data: claim } = await ctx.db.from("api_uploads").update({ processing_at: new Date().toISOString() })
      .eq("id", match[3]).is("processing_at", null).is("completed_at", null).select("id").maybeSingle();
    if (!claim) return failure(409, "in_progress", "Unggahan sedang diproses.");
    const finalKey = String(ticket.storage_key).replace("-upload.", "-verified.");
    try {
      // The client can reuse its PUT URL until expiry. Copy into a separate server-only key.
      const source = await fetch(presignR2GetUrl(config, ticket.storage_key, { expiresInSeconds: 60 }),
        { redirect: "error", cache: "no-store" });
      if (!source.ok || !source.body || Number(source.headers.get("content-length")) !== Number(ticket.size_bytes)) {
        await source.body?.cancel();
        return failure(409, "upload_missing", "Ukuran objek unggahan tidak sesuai.");
      }
      const destination = presignR2PutUrl(config, finalKey, { expiresInSeconds: 300 });
      const copied = await fetch(destination, {
        method: "PUT", body: source.body, duplex: "half", redirect: "error",
        headers: { "Content-Length": String(ticket.size_bytes), "Content-Type": ticket.mime },
      } as RequestInit & { duplex: "half" });
      if (!copied.ok) return failure(503, "copy_failed", "Salinan klip gagal.");
      const head = await fetch(presignR2Url(config, finalKey, { method: "HEAD", expiresInSeconds: 60 }),
        { method: "HEAD", redirect: "error", cache: "no-store" });
      if (!head.ok || Number(head.headers.get("content-length")) !== Number(ticket.size_bytes)) {
        return failure(409, "upload_missing", "Ukuran salinan klip tidak sesuai.");
      }
      const { data, error } = await ctx.db.rpc("api_complete_upload", { p_upload: match[3], p_key: ctx.keyId });
      if (error || !data?.ok) return failure(409, "invalid_state", "Unggahan tidak dapat diselesaikan.");
      if (data.previous_key) await deleteMediaObject(data.previous_key).catch(() => undefined);
      await deleteMediaObject(ticket.storage_key).catch(() => undefined);
      await audit(ctx, request, path, "scenes:write", 200);
      return json({ ok: true });
    } finally {
      await ctx.db.from("api_uploads").update({ processing_at: null }).eq("id", match[3]).is("completed_at", null);
    }
  }
  let body: Record<string, unknown>;
  try { body = await readBody(request); } catch { return failure(400, "invalid_body", "JSON tidak valid."); }
  const filename = typeof body.filename === "string" ? body.filename.trim() : "";
  const size = body.size;
  const settings = await getManualClipSettings(ctx.db);
  const ext = fileExtension(filename);
  if (!filename || filename.length > 200 || !settings.allowedExtensions.includes(ext) ||
    !MANUAL_CLIP_MIME[ext] || typeof size !== "number" || !Number.isSafeInteger(size) ||
    size <= 0 || size > settings.maxSizeMb * 1024 * 1024) {
    return failure(400, "invalid_upload", "Nama, format, atau ukuran klip tidak valid.");
  }
  const key = manualClipStorageKey(match[1], context.scene.scene_order, ext, randomUUID() + "-upload");
  const mime = MANUAL_CLIP_MIME[ext];
  const { data, error } = await ctx.db.from("api_uploads").insert({
    key_id: ctx.keyId, job_id: match[1], scene_id: match[2], storage_key: key,
    filename, mime, size_bytes: size,
  }).select("id").single();
  if (error) return failure(503, "unavailable", "Tiket unggah gagal dibuat.");
  await audit(ctx, request, path, "scenes:write", 200);
  return json({ upload_id: data.id, upload_url: presignR2PutUrl(config, key, { expiresInSeconds: 3600 }), headers: { "Content-Type": mime } });
}

export async function handleApi(request: Request, segments: string[]): Promise<Response> {
  const path = "/" + segments.join("/");
  try {
    const uploadResult = await upload(request, path);
    if (uploadResult) return uploadResult;
    if (request.method === "GET") {
      const response = await readResource(request, path) ?? failure(404, "not_found", "Endpoint tidak ditemukan.");
      const auth = authenticatedRequest(request);
      if (auth && !await audit(auth.context, request, path, auth.scope, response.status)) {
        return failure(503, "unavailable", "Audit permintaan tidak tersedia.");
      }
      return response;
    }
    for (const op of operations) {
      const params = matchPath(op.path, path);
      if (!params || op.method !== request.method) continue;
      const ctx = await authenticate(request, op.scope);
      if (ctx instanceof Response) return ctx;
      return await mutate(request, path, op, params, ctx);
    }
    return failure(404, "not_found", "Endpoint tidak ditemukan.");
  } catch {
    return failure(503, "unavailable", "Permintaan tidak dapat diproses.");
  }
}
