"use client";

export default function DashboardError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div role="alert" className="border-t-2 border-accent bg-surface px-5 py-6 sm:px-6">
      <h1 className="font-serif text-3xl font-medium text-ink">Halaman gagal dimuat.</h1>
      <p className="mt-2 max-w-2xl text-ink">
        Terjadi kesalahan saat mengambil data dari Supabase. Coba muat ulang; jika masih gagal, periksa koneksi dan migrasi database.
      </p>
      {error.digest ? (
        <p className="mt-2 text-sm text-muted">
          Kode insiden: <span className="font-mono">{error.digest}</span>
        </p>
      ) : null}
      <button
        type="button"
        onClick={() => reset()}
        className="motion-safe-color mt-4 inline-flex min-h-11 items-center rounded-[3px] border border-ink px-4 py-2 text-sm font-medium text-ink hover:bg-ink hover:text-paper active:border-accent-strong active:bg-accent-strong active:text-accent-ink"
      >
        Coba muat ulang
      </button>
    </div>
  );
}
