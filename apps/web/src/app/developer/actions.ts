"use server";

import { revalidatePath } from "next/cache";
import { requireAdmin } from "@/lib/auth";
import { createServerSupabase } from "@/lib/supabase/server";
import { adminScopes, validScopes } from "@/lib/public-api/catalog";
import { currentScopes, issueKey, serviceClient } from "@/lib/public-api/server";
import { UUID_PATTERN } from "@/lib/manual-clip-server";

export type DeveloperState = { message: string; key?: string };

async function identity() {
  const client = await createServerSupabase();
  const result = client ? await client.auth.getUser() : null;
  const user = result?.data.user;
  if (!user || !user.email_confirmed_at || result?.error) throw new Error("Login diperlukan.");
  return user.id;
}

export async function createKey(_: DeveloperState, form: FormData): Promise<DeveloperState> {
  try {
    const userId = await identity();
    const db = serviceClient();
    const name = String(form.get("name") ?? "").trim();
    const selected = form.getAll("scope").map(String);
    const permitted = await currentScopes(db, userId);
    if (!name || name.length > 100 || !validScopes(selected) ||
      selected.some((s) => !permitted.includes(s))) {
      return { message: "Nama atau izin key tidak valid." };
    }
    const issued = issueKey();
    const { error } = await db.from("api_keys").insert({
      user_id: userId, name, key_hash: issued.hash, prefix: issued.prefix, scopes: selected,
      expires_at: new Date(Date.now() + 90 * 86400000).toISOString(),
    });
    if (error) return { message: "Key gagal dibuat." };
    revalidatePath("/developer");
    return { message: "Salin key sekarang. Key hanya ditampilkan sekali.", key: issued.key };
  } catch {
    return { message: "Pembuatan key tidak tersedia." };
  }
}

export async function revokeKey(_: DeveloperState, form: FormData): Promise<DeveloperState> {
  try {
    const userId = await identity();
    const id = String(form.get("id") ?? "");
    if (!UUID_PATTERN.test(id)) return { message: "ID tidak valid." };
    const { error } = await serviceClient().from("api_keys")
      .update({ revoked_at: new Date().toISOString() }).eq("id", id).eq("user_id", userId);
    if (error) return { message: "Pencabutan key gagal." };
    revalidatePath("/developer");
    return { message: "Key dicabut." };
  } catch { return { message: "Pencabutan key tidak tersedia." }; }
}

export async function grantPermissions(_: DeveloperState, form: FormData): Promise<DeveloperState> {
  await requireAdmin();
  const id = String(form.get("user_id") ?? "").trim();
  const selected = form.getAll("scope").map(String);
  if (!UUID_PATTERN.test(id) || (selected.length && (!validScopes(selected) ||
    selected.some((s) => adminScopes.includes(s))))) {
    return { message: "ID pengguna atau izin tidak valid." };
  }
  try {
    const db = serviceClient();
    const { data, error } = await db.rpc("api_current_access", { p_user: id });
    if (error || !data?.active) return { message: "Akun aktif tidak ditemukan." };
    const result = await db.from("api_user_permissions").upsert({
      user_id: id, scopes: selected, updated_at: new Date().toISOString(),
    });
    if (result.error) return { message: "Izin gagal disimpan." };
    revalidatePath("/developer");
    return { message: "Izin pengguna diperbarui." };
  } catch { return { message: "Penyimpanan izin tidak tersedia." }; }
}
