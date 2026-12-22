import { createHash, randomBytes } from "node:crypto";
import { createClient, type SupabaseClient } from "@supabase/supabase-js";

import { allowedScopes, type Scope } from "./catalog";

export function serviceClient(): SupabaseClient {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL?.trim();
  const key = process.env.SUPABASE_SERVICE_ROLE_KEY?.trim();
  if (!url || !key) throw new Error("Public API server configuration is incomplete.");
  return createClient(url, key, {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
  });
}

export function hashKey(key: string): string {
  return createHash("sha256").update(key).digest("hex");
}
export function issueKey() {
  const key = `cnd_${randomBytes(32).toString("base64url")}`;
  return { key, hash: hashKey(key), prefix: key.slice(0, 12) };
}
export async function currentScopes(db: SupabaseClient, userId: string): Promise<Scope[]> {
  const { data, error } = await db.rpc("api_current_access", { p_user: userId });
  if (error || !data || data.active !== true) return [];
  return allowedScopes(data.admin === true, data.scopes);
}

export function json(data: unknown, status = 200, extra?: HeadersInit): Response {
  const headers = new Headers(extra);
  headers.set("Cache-Control", "private, no-store");
  return Response.json(data, { status, headers });
}
export function failure(status: number, code: string, message: string, headers?: HeadersInit) {
  return json({ error: { code, message } }, status, headers);
}
export type ApiContext = { db: SupabaseClient; userId: string; keyId: string; admin: boolean };
const requestContexts = new WeakMap<Request, { context: ApiContext; scope: Scope }>();
export function authenticatedRequest(request: Request) {
  return requestContexts.get(request);
}
export async function authenticate(request: Request, scope: Scope): Promise<ApiContext | Response> {
  const match = /^Bearer (cnd_[A-Za-z0-9_-]{43})$/.exec(request.headers.get("authorization") ?? "");
  if (!match) return failure(401, "unauthorized", "Bearer API key diperlukan.", {
    "WWW-Authenticate": "Bearer",
  });
  let db: SupabaseClient;
  try { db = serviceClient(); } catch { return failure(503, "unavailable", "API belum dikonfigurasi."); }
  const { data, error } = await db.rpc("api_authenticate", {
    p_hash: hashKey(match[1]), p_scope: scope,
  });
  if (error || !data) return failure(503, "unavailable", "Autentikasi API tidak tersedia.");
  if (data.status === 401) return failure(401, "unauthorized", "API key tidak berlaku.");
  if (data.status === 429) return failure(429, "rate_limited", "Batas permintaan tercapai.", {
    "Retry-After": String(data.retry_after ?? 60),
  });
  if (data.status !== 200 || !allowedScopes(data.admin === true, [scope]).includes(scope)) {
    return failure(403, "forbidden", "Izin tidak mencukupi.");
  }
  const context = { db, userId: data.user_id, keyId: data.key_id, admin: data.admin === true };
  requestContexts.set(request, { context, scope });
  return context;
}
