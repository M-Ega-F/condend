import type { Metadata } from "next";

import { LogList } from "@/components/log-list";
import { ErrorState } from "@/components/page-states";
import { requireAdmin } from "@/lib/auth";
import { getLogs } from "@/lib/queries";

export const metadata: Metadata = { title: "Log aktivitas" };

export default async function ActivityPage() {
  const { supabase } = await requireAdmin();
  const result = await getLogs(supabase);

  if (!result.ok) {
    return (
      <ErrorState
        title="Log aktivitas gagal dimuat"
        message={result.message}
        hint="Pastikan migrasi Supabase sudah diterapkan dan koneksi database berjalan."
        retryHref="/aktivitas"
      />
    );
  }

  const logs = result.data;

  return (
    <>
      <h1 className="font-serif text-4xl font-medium text-ink sm:text-5xl">Log aktivitas</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-ink">
        Catatan tahapan dari worker dan pipeline, terbaru di atas. Menampilkan hingga 50 entri terakhir.
      </p>

      {logs.length === 0 ? (
        <div className="mt-6 border-b border-rule py-6">
          <p className="font-medium text-ink">Belum ada log aktivitas.</p>
          <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted">
            Worker menulis log saat mengklaim job, berpindah tahap, atau gagal. Setelah job pertama diproses, jejaknya muncul di sini.
          </p>
        </div>
      ) : (
        <div className="mt-8">
          <LogList logs={logs} />
        </div>
      )}
    </>
  );
}
