export function sanitizeNextPath(value: string | null | undefined): string {
  if (!value) {
    return "/";
  }
  if (!value.startsWith("/") || value.startsWith("//") || value.includes("\\")) {
    return "/";
  }
  if (value === "/login" || value.startsWith("/login?") || value.startsWith("/auth/")) {
    return "/";
  }
  return value;
}
