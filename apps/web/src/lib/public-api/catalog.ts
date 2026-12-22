// The same catalog drives key issuance, authorization and API documentation.
export const scopes = [
  "sources:read", "sources:write", "ingestion:read", "ingestion:write",
  "articles:read", "scripts:read", "scripts:review", "jobs:read", "jobs:write",
  "scenes:read", "scenes:write", "videos:read", "videos:delete",
  "usage:read", "logs:read", "settings:read", "settings:write",
] as const;
export type Scope = (typeof scopes)[number];
export const adminScopes: readonly Scope[] = [
  "videos:delete", "usage:read", "logs:read", "settings:read", "settings:write",
];
export function allowedScopes(admin: boolean, grants: unknown): Scope[] {
  if (admin) return [...scopes];
  const list = Array.isArray(grants) ? grants : [];
  return scopes.filter((s) => !adminScopes.includes(s) && list.includes(s));
}
export function validScopes(value: unknown): value is Scope[] {
  return Array.isArray(value) && value.length > 0 &&
    value.every((s) => typeof s === "string" && (scopes as readonly string[]).includes(s)) &&
    new Set(value).size === value.length;
}
