import type { Metadata } from "next";
import Link from "next/link";

import { EmptyBlock, ErrorState } from "@/components/page-states";
import { ArticleStatusTag, ExtractionStatusTag } from "@/components/tags";
import { requireAdmin } from "@/lib/auth";
import { formatDateTime } from "@/lib/format";
import { getArticles } from "@/lib/queries";

import { enqueueJobAction } from "../actions";

export const metadata: Metadata = { title: "Artikel" };

export default async function ArticlesPage() {
  const { supabase } = await requireAdmin();
  const result = await getArticles(supabase);

  if (!result.ok) {
    return (
      <ErrorState
        title="Artikel gagal dimuat"
        message={result.message}
        hint="Pastikan migrasi Supabase sudah diterapkan dan koneksi database berjalan."
        retryHref="/artikel"
      />
    );
  }

  const articles = result.data;

  return (
    <>
      <h1 className="font-serif text-4xl font-medium text-ink sm:text-5xl">Artikel</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-ink">
        50 artikel terbaru hasil pengambilan RSS. Status ekstraksi dan penanda duplikat membantu
        menilai kualitas sumber sebelum artikel masuk produksi.
      </p>

      {articles.length === 0 ? (
        <div className="mt-8">
          <EmptyBlock title="Belum ada artikel tersimpan.">
            Jalankan polling dari halaman Sumber RSS, atau tunggu jadwal harian 06:00 WIB. Artikel
            yang berhasil diambil dan diekstrak akan tampil di sini.
          </EmptyBlock>
        </div>
      ) : (
        <ul className="mt-6">
          {articles.map((article) => (
            <li key={article.id} className="border-b border-rule py-5">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2">
                <a
                  href={article.canonical_url}
                  target="_blank"
                  rel="noreferrer"
                  className="motion-safe-color inline-flex min-h-11 max-w-3xl items-center font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent"
                >
                  {article.title}
                </a>
                <ArticleStatusTag status={article.status} />
              </div>
              <p className="mt-1 text-sm text-muted">
                {article.sourceName ?? "sumber tidak diketahui"} · terbit{" "}
                {formatDateTime(article.published_at)} · diambil{" "}
                {formatDateTime(article.discovered_at)}
              </p>
              <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1">
                <ExtractionStatusTag status={article.extraction_status} />
                {article.extraction_method ? (
                  <span className="text-sm text-muted">metode: {article.extraction_method}</span>
                ) : null}
                {article.near_duplicate_of ? (
                  <span className="text-sm font-medium text-warn">
                    mirip artikel lain (kemungkinan duplikat)
                  </span>
                ) : null}
              </div>
              {article.extraction_error ? (
                <p className="mt-2 max-w-3xl border-l-2 border-accent pl-3 text-sm break-words text-accent">
                  {article.extraction_error}
                </p>
              ) : null}
              {article.openJobId ? (
                <Link
                  href={`/antrean/${article.openJobId}`}
                  className="motion-safe-color mt-2 inline-flex min-h-11 items-center justify-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent"
                >
                  Buka job produksi
                </Link>
              ) : (
                <form action={enqueueJobAction} className="mt-2">
                  <input type="hidden" name="article_id" value={article.id} />
                  <button
                    type="submit"
                    className="motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent"
                  >
                    Antrekan produksi
                  </button>
                </form>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
