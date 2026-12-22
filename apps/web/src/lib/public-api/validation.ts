import type { Operation } from "./operations";

export const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function matchPath(template: string, path: string): Record<string, string> | null {
  const a = template.split("/"), b = path.split("/");
  if (a.length !== b.length) return null;
  const params: Record<string, string> = {};
  for (let i = 0; i < a.length; i++) {
    const param = /^\{(\w+)\}$/.exec(a[i]);
    if (param) {
      if (!UUID_PATTERN.test(b[i])) return null;
      params[param[1]] = b[i];
    } else if (a[i] !== b[i]) return null;
  }
  return params;
}

export async function readBody(request: Request): Promise<Record<string, unknown>> {
  const reader = request.body?.getReader();
  if (!reader) return {};
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 65536) { await reader.cancel(); throw new Error("size"); }
    chunks.push(value);
  }
  if (!size) return {};
  const body: unknown = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  if (!body || typeof body !== "object" || Array.isArray(body)) throw new Error("body");
  return body as Record<string, unknown>;
}

export function makeForm(op: Operation, params: Record<string, string>, body: Record<string, unknown>): FormData | null {
  const fields = new Set(op.fields.map(f => f.name));
  if (Object.keys(body).some(k => !fields.has(k))) return null;
  const form = new FormData();
  for (const [key, value] of Object.entries(params)) form.set(key, value);
  for (const field of op.fields) {
    const value = body[field.name];
    if (value === undefined || value === null) {
      if (field.required) return null;
      continue;
    }
    if (field.type === "number") {
      if (typeof value !== "number" || !Number.isFinite(value) || value < 0) return null;
      form.set(field.name, String(value));
    } else if (field.type === "boolean") {
      if (typeof value !== "boolean") return null;
      form.set(field.name, value ? "1" : "0");
    } else {
      if (typeof value !== "string" || value.length > 4096 || (field.required && !value.trim())) return null;
      if ((field.name.endsWith("_id") || field.name === "script_id") && value && !UUID_PATTERN.test(value)) return null;
      form.set(field.name, value);
    }
  }
  return form;
}
