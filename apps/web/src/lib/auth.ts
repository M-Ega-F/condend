import { cache } from "react";
import { redirect } from "next/navigation";
import type { SupabaseClient } from "@supabase/supabase-js";

import { createServerSupabase } from "./supabase/server";

export type AdminContext = {
  supabase: SupabaseClient;
  email: string | null;
  userId: string | null;
};

export const requireAdmin = cache(async (): Promise<AdminContext> => {
  const supabase = await createServerSupabase();
  if (!supabase) {
    redirect("/login");
  }

  const { data: claimsData, error: claimsError } = await supabase.auth.getClaims();
  if (claimsError || !claimsData?.claims) {
    redirect("/login");
  }

  const { data: isAdmin, error: adminError } = await supabase.rpc("is_admin");
  if (adminError) {
    throw new Error(`Pemeriksaan akses admin gagal: ${adminError.message}`);
  }
  if (isAdmin !== true) {
    redirect("/akses-ditolak");
  }

  const email = typeof claimsData.claims.email === "string" ? claimsData.claims.email : null;
  const userId = typeof claimsData.claims.sub === "string" ? claimsData.claims.sub : null;
  return { supabase, email, userId };
});
