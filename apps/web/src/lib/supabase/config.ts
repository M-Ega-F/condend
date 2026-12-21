export type SupabaseEnv = {
  url: string;
  key: string;
};

// Bracket access keeps these values readable at server runtime, not only at build time.
export function getSupabaseEnv(): SupabaseEnv | null {
  const url = (process.env["NEXT_PUBLIC_SUPABASE_URL"] ?? "").trim();
  const key = (
    process.env["NEXT_PUBLIC_SUPABASE_ANON_KEY"] ??
    process.env["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"] ??
    ""
  ).trim();

  if (!url || !key) {
    return null;
  }

  return { url, key };
}
