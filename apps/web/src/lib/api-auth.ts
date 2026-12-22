import type { SupabaseClient } from "@supabase/supabase-js";

import { createServerSupabase } from "./supabase/server";

export type ApiAuthResult =
  | { ok: true; supabase: SupabaseClient; email: string | null; userId: string | null }
  | { ok: false; status: number; message: string };

// API route flavor of requireAdmin: returns status codes instead of redirects.
export async function requireAdminApi(): Promise<ApiAuthResult> {
  const supabase = await createServerSupabase();
  if (!supabase) {
    return { ok: false, status: 503, message: "Koneksi Supabase belum dikonfigurasi." };
  }

  const { data: claimsData, error: claimsError } = await supabase.auth.getClaims();
  if (claimsError || !claimsData?.claims) {
    return { ok: false, status: 401, message: "Sesi login diperlukan untuk mengakses media." };
  }

  const { data: isAdmin, error: adminError } = await supabase.rpc("is_admin");
  if (adminError) {
    return {
      ok: false,
      status: 503,
      message: `Pemeriksaan akses admin gagal: ${adminError.message}`,
    };
  }
  if (isAdmin !== true) {
    return { ok: false, status: 403, message: "Akun ini tidak punya akses admin." };
  }

  const email = typeof claimsData.claims.email === "string" ? claimsData.claims.email : null;
  const userId = typeof claimsData.claims.sub === "string" ? claimsData.claims.sub : null;
  return { ok: true, supabase, email, userId };
}
