import { operations, resources } from "./operations";

type Entry = Record<string, unknown>;
const paths: Record<string, Entry> = {};
const uuid = { type: "string", format: "uuid" };
const parameter = (name: string, location: "path" | "query", schema: Entry = uuid) => ({
  name, in: location, required: location === "path", schema,
});
const content = (schema: Entry) => ({ "application/json": { schema } });
const numeric = new Set(["version", "progress", "retry_count", "max_retries", "scene_order",
  "duration_seconds", "width", "height", "fps", "file_size_bytes", "size_bytes", "units",
  "estimated_cost_usd", "quality_score", "eligibility_score", "duration_ms", "items_found", "items_imported", "items_failed"]);
const structured = new Set(["main_facts", "entities", "prompt_pack"]);
function recordSchema(columns: string): Entry {
  const properties: Entry = {};
  for (const field of columns.split(",")) {
    properties[field] = field === "id" || field.endsWith("_id") ? { type: ["string", "null"], format: "uuid" }
      : numeric.has(field) ? { type: ["number", "null"] }
      : field === "enabled" ? { type: "boolean" }
      : structured.has(field) ? {} : { type: ["string", "null"] };
  }
  return { type: "object", properties };
}
const errorSchema = { type: "object", properties: { error: {
  type: "object", properties: { code: { type: "string" }, message: { type: "string" } },
} } };
const responses = {
  "200": { description: "Berhasil", content: content({ type: "object", properties: { ok: { type: "boolean" } } }) },
  "400": { description: "Input tidak valid", content: content(errorSchema) },
  "401": { description: "API key tidak berlaku", content: content(errorSchema) },
  "403": { description: "Izin tidak mencukupi", content: content(errorSchema) },
  "404": { description: "Data tidak ditemukan", content: content(errorSchema) },
  "409": { description: "Konflik atau status tidak sesuai", content: content(errorSchema) },
  "429": { description: "Batas permintaan tercapai", content: content(errorSchema) },
  "503": { description: "Layanan tidak tersedia", content: content(errorSchema) },
};
const read = (scope: string, parameters: unknown[] = [], list = false, record: Entry = { type: "object", additionalProperties: true }) => ({
  summary: `Baca ${scope.split(":")[0]}`, description: `Izin: ${scope}`, parameters,
  responses: { ...responses, "200": { description: "Data berhasil dibaca", content: content({
    type: "object", properties: { data: list
      ? { type: "array", items: record }
      : record,
      ...(list ? { limit: { type: "integer" }, offset: { type: "integer" } } : {}),
    },
  }) } },
});
for (const [name, resource] of Object.entries(resources)) {
  const query = [
    parameter("limit", "query", { type: "integer", minimum: 1, maximum: 100, default: 50 }),
    parameter("offset", "query", { type: "integer", minimum: 0, default: 0 }),
    ...(resource.parent ? [{ ...parameter("job_id", "query"), required: true }] : []),
  ];
  const record = recordSchema(resource.columns);
  paths[`/${name}`] = { get: read(resource.scope, query, true, record) };
  if (!resource.parent) paths[`/${name}/{id}`] = { get: read(resource.scope, [parameter("id", "path")], false, record) };
}
for (const op of operations) {
  const parameters = [...op.path.matchAll(/\{(\w+)\}/g)].map(m => parameter(m[1], "path"));
  const properties: Entry = {};
  for (const f of op.fields) properties[f.name] = {
    type: f.type ?? "string",
    ...(f.name.endsWith("_id") ? { format: "uuid" } : {}),
  };
  const item = paths[op.path] ??= {};
  item[op.method.toLowerCase()] = {
    summary: op.description, description: `Izin: ${op.scope}`,
    parameters: [...parameters, { name: "Idempotency-Key", in: "header", required: true,
      schema: { type: "string", minLength: 8, maxLength: 128 } }],
    ...(op.fields.length ? { requestBody: { required: true, content: { "application/json": {
      schema: { type: "object", additionalProperties: false, properties,
        required: op.fields.filter(f => f.required).map(f => f.name) },
    } } } } : {}),
    responses,
  };
}
paths["/settings"] = { get: read("settings:read", [], true, {
  type: "object", properties: { key: { type: "string" }, value: {}, updated_at: { type: "string" } },
}) };
for (const kind of ["file", "thumbnail", "subtitle"]) {
  paths[`/videos/{id}/files/${kind}`] = { get: {
    ...read("videos:read", [parameter("id", "path")]),
    responses: { ...responses, "200": { description: "Tautan R2 berlaku 300 detik", content: content({
      type: "object", properties: { url: { type: "string", format: "uri" }, expires_in: { type: "integer" } },
    }) } },
  } };
}
for (const kind of ["scenes", "assets"]) {
  paths[`/jobs/{id}/${kind}`] = { get: read("scenes:read", [parameter("id", "path")]) };
}
paths["/jobs/{id}/prompt-pack"] = { get: read("scenes:read", [parameter("id", "path")]) };
paths["/jobs/{id}/scripts"] = { get: read("scripts:read", [parameter("id", "path")], true) };
paths["/articles/{id}/scripts"] = { get: read("scripts:read", [parameter("id", "path")], true) };
paths["/articles/{id}/analysis"] = { get: read("articles:read", [parameter("id", "path")], true) };
const uploadPath = "/jobs/{id}/scenes/{sceneId}/uploads";
const uploadParams = [parameter("id", "path"), parameter("sceneId", "path")];
paths[uploadPath] = { post: {
  summary: "Buat tiket unggah R2", description: "Izin: scenes:write. PUT file ke upload_url, lalu complete.",
  parameters: uploadParams,
  requestBody: { required: true, content: { "application/json": { schema: {
    type: "object", required: ["filename", "size"], properties: {
      filename: { type: "string", example: "clip.mp4" }, size: { type: "integer", minimum: 1 },
    },
  } } } }, responses: { ...responses, "200": { description: "Tiket unggah", content: content({
    type: "object", properties: { upload_id: uuid, upload_url: { type: "string", format: "uri" },
      headers: { type: "object", additionalProperties: { type: "string" } } },
  }) } },
} };
paths[`${uploadPath}/{uploadId}/complete`] = { post: {
  summary: "Selesaikan unggahan", description: "Izin: scenes:write",
  parameters: [...uploadParams, parameter("uploadId", "path")], responses,
} };

export const openapi = {
  openapi: "3.1.0",
  info: { title: "Condend Public API", version: "1.0.0",
    description: "Gunakan API key dari /developer. Operasi perubahan memerlukan Idempotency-Key. Unggah memakai tiket R2." },
  servers: [{ url: "/api/v1" }],
  security: [{ bearerAuth: [] }],
  components: { securitySchemes: { bearerAuth: { type: "http", scheme: "bearer" } } },
  paths,
};
