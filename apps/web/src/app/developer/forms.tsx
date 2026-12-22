"use client";

import { useActionState } from "react";
import { createKey, grantPermissions, revokeKey } from "./actions";
import type { DeveloperState } from "./actions";
import { adminScopes, scopes, type Scope } from "@/lib/public-api/catalog";

const initial = { message: "" };
const button = "rounded border border-rule-strong px-4 py-2 text-sm font-semibold";
export function DeveloperForms({ permitted, keys, grants, admin }: {
  permitted: Scope[];
  keys: { id: string; name: string; prefix: string; revoked_at: string | null; expires_at: string | null }[];
  grants: { user_id: string; scopes: string[] }[];
  admin: boolean;
}) {
  const [created, create, creating] = useActionState<DeveloperState, FormData>(createKey, initial);
  const [revoked, revoke, revoking] = useActionState(revokeKey, initial);
  const [granted, grant, granting] = useActionState(grantPermissions, initial);
  return <div className="space-y-8">
    <form action={create} className="space-y-3">
      <h2 className="text-xl font-semibold">Buat API key</h2>
      <input name="name" required maxLength={100} placeholder="Nama integrasi" className="border p-2" />
      <fieldset className="grid gap-2 sm:grid-cols-2">
        <legend>Izin key</legend>
        {permitted.map(s => <label key={s}><input type="checkbox" name="scope" value={s} /> {s}</label>)}
      </fieldset>
      <button className={button} disabled={creating}>Buat key</button>
      <p role="status">{created.message}</p>
      {created.key && <code className="block break-all border p-3">{created.key}</code>}
    </form>
    <section className="space-y-3">
      <h2 className="text-xl font-semibold">Key saya</h2>
      {keys.map(k => <form key={k.id} action={revoke} className="flex flex-wrap items-center gap-3">
        <span>{k.name} ({k.prefix}…)</span>
        {k.expires_at && <span className="text-sm">Berlaku sampai {k.expires_at.slice(0, 10)}</span>}
        {k.revoked_at ? <span>Dicabut</span> : <>
          <input type="hidden" name="id" value={k.id} />
          <button className={button} disabled={revoking}>Cabut</button>
        </>}
      </form>)}
      <p role="status">{revoked.message}</p>
    </section>
    {admin && <form action={grant} className="space-y-3">
      <h2 className="text-xl font-semibold">Izin pengguna</h2>
      <input name="user_id" required placeholder="UUID pengguna Supabase" className="border p-2" />
      <fieldset className="grid gap-2 sm:grid-cols-2">
        <legend>Izin yang menggantikan izin sebelumnya</legend>
        {scopes.filter(s => !adminScopes.includes(s)).map(s =>
          <label key={s}><input type="checkbox" name="scope" value={s} /> {s}</label>)}
      </fieldset>
      <button className={button} disabled={granting}>Simpan izin</button>
      <p role="status">{granted.message}</p>
      {grants.map(g => <p key={g.user_id} className="break-all text-sm">
        {g.user_id}: {g.scopes.join(", ") || "tanpa izin"}
      </p>)}
    </form>}
  </div>;
}
