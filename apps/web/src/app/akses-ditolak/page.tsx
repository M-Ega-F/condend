import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { Brand, DoubleRule } from "@/components/brand";
import { ThemeToggle } from "@/components/theme-toggle";
import { createServerSupabase } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Akses ditolak" };

export default async function AccessDeniedPage() {
  const supabase = await createServerSupabase();
  if (!supabase) {
    redirect("/login");
  }

  const { data } = await supabase.auth.getClaims();
  if (!data?.claims) {
    redirect("/login");
  }

  const email = typeof data.claims.email === "string" ? data.claims.email : null;

  return (
    <div className="mx-auto flex w-full max-w-xl flex-1 flex-col px-5 py-6 sm:px-8 sm:py-10">
      <div className="flex justify-end">
        <ThemeToggle />
      </div>

      <div className="mt-4">
        <Brand />
      </div>
      <DoubleRule className="mt-4" />

      <main id="konten" tabIndex={-1} className="mt-10">
        <h1 className="font-serif text-4xl leading-tight font-medium text-ink sm:text-5xl">
          Akun ini belum terdaftar sebagai admin.
        </h1>
        <p className="mt-4 break-words text-ink">
          {email ? (
            <>
              Anda masuk sebagai <span className="font-semibold">{email}</span>.{" "}
            </>
          ) : null}
          Dashboard hanya terbuka untuk email yang tercantum di{" "}
          <code className="font-mono text-sm">app_settings.admin_emails</code>.
        </p>
        <p className="mt-3 text-sm leading-relaxed text-muted">
          Minta operator menambahkan email Anda ke daftar allowlist lewat SQL di Supabase, lalu muat ulang
          halaman ini. Tidak perlu keluar untuk mencoba lagi.
        </p>

        <form action="/auth/signout" method="post" className="mt-6">
          <button
            type="submit"
            className="motion-safe-color inline-flex min-h-11 items-center rounded-[3px] border border-ink px-4 py-2 text-sm font-medium text-ink hover:bg-ink hover:text-paper active:border-accent-strong active:bg-accent-strong active:text-accent-ink"
          >
            Keluar dari akun ini
          </button>
        </form>
      </main>
    </div>
  );
}
