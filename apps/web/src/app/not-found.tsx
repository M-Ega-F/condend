import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Halaman tidak ditemukan",
};

export default function NotFound() {
  return (
    <main id="konten" tabIndex={-1} className="mx-auto flex w-full max-w-xl flex-1 flex-col justify-center px-5 py-16 sm:px-8">
      <p className="text-sm text-muted">404</p>
      <h1 className="mt-2 font-serif text-4xl font-medium leading-tight text-ink sm:text-5xl">
        Halaman tidak ditemukan.
      </h1>
      <p className="mt-3 max-w-md text-ink">
        Alamat yang Anda buka tidak ada di meja produksi Condend.
      </p>
      <Link
        href="/"
        className="motion-safe-color mt-6 inline-flex min-h-11 w-fit items-center text-sm font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent"
      >
        Kembali ke ringkasan
      </Link>
    </main>
  );
}
