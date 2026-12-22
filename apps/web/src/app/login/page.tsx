import type { Metadata } from "next";
import Link from "next/link";

import { Brand, DoubleRule } from "@/components/brand";
import { ThemeToggle } from "@/components/theme-toggle";
import { sanitizeNextPath } from "@/lib/paths";
import { getSupabaseEnv } from "@/lib/supabase/config";
import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Masuk" };

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string | string[]; error?: string | string[] }>;
}) {
  const params = await searchParams;
  const nextPath = sanitizeNextPath(typeof params.next === "string" ? params.next : undefined);
  const linkError = params.error === "tautan";
  const config = getSupabaseEnv();

  return (
    <div className="mx-auto flex w-full max-w-xl flex-1 flex-col px-5 py-6 sm:px-8 sm:py-10">
      <div className="flex justify-end">
        <ThemeToggle />
      </div>

      <div className="mt-4">
        <Brand />
        <p className="mt-1 text-sm text-muted">Meja produksi video dari RSS</p>
      </div>
      <DoubleRule className="mt-4" />

      <main id="konten" tabIndex={-1} className="mt-10">
        <h1 className="font-serif text-4xl leading-tight font-medium text-ink sm:text-5xl">
          Masuk ke meja produksi
        </h1>
        <p className="mt-3 max-w-md text-ink">
          Gunakan akun admin yang sudah dibuat di Supabase untuk memantau antrean job dan log aktivitas.
        </p>

        {linkError ? (
          <p role="alert" className="mt-6 border-l-2 border-accent pl-3 text-sm font-medium text-accent">
            Tautan masuk tidak valid atau sudah kedaluwarsa. Masuk dengan email dan kata sandi.
          </p>
        ) : null}

        {config ? (
          <LoginForm nextPath={nextPath} supabaseUrl={config.url} supabaseKey={config.key} />
        ) : (
          <section role="alert" className="mt-8 border-t-2 border-accent bg-surface px-5 py-6">
            <h2 className="font-serif text-2xl font-medium text-ink">
              Dashboard belum terhubung ke Supabase
            </h2>
            <p className="mt-2 text-ink">
              Form masuk disembunyikan sampai koneksi tersedia. Lengkapi konfigurasi berikut:
            </p>
            <ol className="mt-3 list-decimal space-y-2 pl-5 text-ink marker:text-muted">
              <li>
                Salin <code className="font-mono text-sm">apps/web/.env.example</code> menjadi{" "}
                <code className="font-mono text-sm">apps/web/.env.local</code>.
              </li>
              <li>
                Isi <code className="font-mono text-sm break-all">NEXT_PUBLIC_SUPABASE_URL</code> dan{" "}
                <code className="font-mono text-sm break-all">NEXT_PUBLIC_SUPABASE_ANON_KEY</code> dari
                project Supabase Cloud.
              </li>
              <li>Mulai ulang server, lalu muat ulang halaman ini.</li>
            </ol>
          </section>
        )}
        <p className="mt-6 text-sm">
          <Link className="underline" href="/login?next=/developer">Masuk ke Developer API</Link>
          {" · "}<Link className="underline" href="/api-docs">Dokumentasi API</Link>
        </p>
      </main>
    </div>
  );
}
