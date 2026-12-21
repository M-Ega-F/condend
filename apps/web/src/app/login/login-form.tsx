"use client";

import { useState, type FormEvent } from "react";
import { createBrowserClient } from "@supabase/ssr";

const INPUT_CLASS =
  "mt-1.5 block min-h-11 w-full rounded-[3px] border border-rule-strong bg-surface px-3 py-2 text-base text-ink placeholder:text-muted hover:border-ink focus:border-ink disabled:cursor-not-allowed disabled:opacity-60";
const BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 w-full items-center justify-center rounded-[3px] border border-accent bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink hover:border-accent-strong hover:bg-accent-strong active:border-ink active:bg-ink active:text-paper disabled:cursor-not-allowed disabled:border-rule-strong disabled:bg-surface disabled:text-muted sm:w-auto";

function translateSignInError(message: string): string {
  if (/invalid login credentials/i.test(message)) {
    return "Email atau kata sandi tidak cocok.";
  }
  if (/email not confirmed/i.test(message)) {
    return "Email belum dikonfirmasi. Minta operator mengonfirmasi akun Anda di Supabase.";
  }
  if (/rate limit|too many/i.test(message)) {
    return "Terlalu banyak percobaan masuk. Tunggu beberapa menit lalu coba lagi.";
  }
  return "Gagal masuk. Coba lagi beberapa saat lagi.";
}

export function LoginForm({
  nextPath,
  supabaseUrl,
  supabaseKey,
}: {
  nextPath: string;
  supabaseUrl: string;
  supabaseKey: string;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) {
      return;
    }

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) {
      setError("Isi email dan kata sandi terlebih dahulu.");
      return;
    }

    setPending(true);
    setError(null);

    try {
      const supabase = createBrowserClient(supabaseUrl, supabaseKey);
      const { error: signInError } = await supabase.auth.signInWithPassword({
        email: trimmedEmail,
        password,
      });

      if (signInError) {
        setError(translateSignInError(signInError.message));
        setPending(false);
        return;
      }

      window.location.assign(nextPath);
    } catch {
      setError("Tidak dapat menghubungi Supabase. Periksa koneksi Anda lalu coba lagi.");
      setPending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="mt-8 max-w-md space-y-5">
      {error ? (
        <p id="galat-masuk" role="alert" className="border-l-2 border-accent pl-3 text-sm font-medium text-accent">
          {error}
        </p>
      ) : null}

      <div>
        <label htmlFor="email" className="block text-sm font-medium text-ink">
          Email
        </label>
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          inputMode="email"
          required
          value={email}
          onChange={(event) => {
            setEmail(event.target.value);
            if (error) setError(null);
          }}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "galat-masuk" : undefined}
          className={INPUT_CLASS}
        />
      </div>

      <div>
        <label htmlFor="password" className="block text-sm font-medium text-ink">
          Kata sandi
        </label>
        <input
          id="password"
          name="password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(event) => {
            setPassword(event.target.value);
            if (error) setError(null);
          }}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "galat-masuk" : undefined}
          className={INPUT_CLASS}
        />
      </div>

      <button type="submit" disabled={pending} className={BUTTON_CLASS}>
        {pending ? "Memeriksa akun..." : "Masuk ke meja produksi"}
      </button>

      <p className="text-sm text-muted">
        Akun admin dibuat lewat dashboard Supabase. Pendaftaran mandiri tidak tersedia.
      </p>
    </form>
  );
}
