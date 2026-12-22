import Link from "next/link";
import { redirect } from "next/navigation";
import { createServerSupabase } from "@/lib/supabase/server";
import { currentScopes, serviceClient } from "@/lib/public-api/server";
import { DeveloperForms } from "./forms";

export const dynamic = "force-dynamic";
export default async function DeveloperPage() {
  const session = await createServerSupabase();
  const result = session ? await session.auth.getUser() : null;
  const user = result?.data.user;
  if (!user || result?.error) redirect("/login?next=/developer");
  const db = serviceClient();
  const permitted = await currentScopes(db, user.id);
  const { data: access } = await db.rpc("api_current_access", { p_user: user.id });
  const { data: keys, error } = await db.from("api_keys")
    .select("id,name,prefix,revoked_at,expires_at").eq("user_id", user.id).order("created_at", { ascending: false });
  if (error) throw new Error("Daftar key tidak tersedia.");
  const grants = access?.admin === true
    ? (await db.from("api_user_permissions").select("user_id,scopes").order("user_id")).data ?? []
    : [];
  return <main className="mx-auto max-w-3xl space-y-6 p-6 text-ink">
    <h1 className="font-serif text-4xl">Developer API Condend</h1>
    <Link href="/api-docs" className="underline">Buka Swagger UI</Link>
    {!permitted.length && <p>Hubungi admin untuk mendapatkan izin API.</p>}
    <DeveloperForms permitted={permitted} keys={keys ?? []} grants={grants} admin={access?.admin === true} />
  </main>;
}
