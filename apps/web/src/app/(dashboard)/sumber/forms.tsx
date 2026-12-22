"use client";

import { useActionState } from "react";

import type { ActionState } from "@/lib/action-state";
import type { SourceRow } from "@/lib/types";

import {
  addSourceAction,
  deleteSourceAction,
  pollSourceAction,
  queueImportAction,
  toggleSourceAction,
} from "../actions";

const INPUT_CLASS =
  "mt-1.5 block min-h-11 w-full rounded-[3px] border border-rule-strong bg-surface px-3 py-2 text-base text-ink placeholder:text-muted hover:border-ink focus:border-ink disabled:cursor-not-allowed disabled:opacity-60";
const LABEL_CLASS = "block text-sm font-medium text-ink";
const BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-accent bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink hover:border-accent-strong hover:bg-accent-strong active:border-ink active:bg-ink active:text-paper disabled:cursor-not-allowed disabled:border-rule-strong disabled:bg-surface disabled:text-muted";
const QUIET_BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent disabled:cursor-not-allowed disabled:opacity-60";

function FormMessage({ state, id }: { state: ActionState; id: string }) {
  if (!state) {
    return null;
  }
  return (
    <p
      id={id}
      role="alert"
      className={`text-sm font-medium ${state.ok ? "text-ok" : "text-accent"}`}
    >
      {state.message}
    </p>
  );
}

export function AddSourceForm() {
  const [state, formAction, pending] = useActionState<ActionState, FormData>(addSourceAction, null);
  const errorId = state && !state.ok ? "tambah-sumber-galat" : undefined;

  return (
    <form action={formAction} className="mt-4 grid gap-4 sm:grid-cols-2">
      <div>
        <label htmlFor="source-name" className={LABEL_CLASS}>
          Nama sumber
        </label>
        <input
          id="source-name"
          name="name"
          type="text"
          required
          placeholder="CNBC Indonesia"
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="source-feed-url" className={LABEL_CLASS}>
          URL feed
        </label>
        <input
          id="source-feed-url"
          name="feed_url"
          type="url"
          inputMode="url"
          required
          placeholder="https://contoh.com/rss"
          aria-describedby={errorId}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="source-website-url" className={LABEL_CLASS}>
          URL situs (opsional)
        </label>
        <input
          id="source-website-url"
          name="website_url"
          type="url"
          inputMode="url"
          placeholder="https://contoh.com"
          aria-describedby={errorId}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="source-category" className={LABEL_CLASS}>
          Kategori (opsional)
        </label>
        <input
          id="source-category"
          name="category"
          type="text"
          placeholder="berita"
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="source-language" className={LABEL_CLASS}>
          Bahasa
        </label>
        <select id="source-language" name="language" className={INPUT_CLASS}>
          <option value="id">Indonesia</option>
          <option value="en">Inggris</option>
        </select>
      </div>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
        <button type="submit" disabled={pending} className={BUTTON_CLASS}>
          {pending ? "Menyimpan..." : "Tambah sumber"}
        </button>
        <FormMessage state={state} id="tambah-sumber-galat" />
      </div>
    </form>
  );
}

export function PollButton({
  sourceId,
  label = "Poll sekarang",
}: {
  sourceId?: string;
  label?: string;
}) {
  const [state, formAction, pending] = useActionState<ActionState, FormData>(
    pollSourceAction,
    null,
  );

  return (
    <form action={formAction} className="inline-flex flex-wrap items-center gap-2">
      {sourceId ? <input type="hidden" name="source_id" value={sourceId} /> : null}
      <button type="submit" disabled={pending} className={QUIET_BUTTON_CLASS}>
        {pending ? "Mengirim..." : label}
      </button>
      {state ? (
        <span role="alert" className={`text-sm ${state.ok ? "text-ok" : "text-accent"}`}>
          {state.message}
        </span>
      ) : null}
    </form>
  );
}

export function SourceRowActions({ source }: { source: SourceRow }) {
  return (
    <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
      <PollButton sourceId={source.id} label="Poll sumber ini" />
      <form action={toggleSourceAction} className="inline-flex">
        <input type="hidden" name="id" value={source.id} />
        <input type="hidden" name="enabled" value={source.enabled ? "0" : "1"} />
        <button type="submit" className={QUIET_BUTTON_CLASS}>
          {source.enabled ? "Nonaktifkan" : "Aktifkan"}
        </button>
      </form>
      <form
        action={deleteSourceAction}
        className="inline-flex"
        onSubmit={(event) => {
          const confirmed = window.confirm(
            `Hapus ${source.name}? Artikel dan riwayat dari sumber ini ikut terhapus.`,
          );
          if (!confirmed) {
            event.preventDefault();
          }
        }}
      >
        <input type="hidden" name="id" value={source.id} />
        <button type="submit" className={QUIET_BUTTON_CLASS}>
          Hapus sumber
        </button>
      </form>
    </div>
  );
}

export function ImportHistoryForm({ sources }: { sources: SourceRow[] }) {
  const [state, formAction, pending] = useActionState<ActionState, FormData>(
    queueImportAction,
    null,
  );
  const errorId = state && !state.ok ? "impor-historis-galat" : undefined;

  return (
    <form action={formAction} className="mt-4 grid gap-4 sm:grid-cols-3">
      <div>
        <label htmlFor="import-source" className={LABEL_CLASS}>
          Sumber
        </label>
        <select id="import-source" name="source_id" className={INPUT_CLASS}>
          <option value="">Semua sumber aktif</option>
          {sources.map((source) => (
            <option key={source.id} value={source.id}>
              {source.name}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label htmlFor="import-from" className={LABEL_CLASS}>
          Tanggal awal
        </label>
        <input
          id="import-from"
          name="range_from"
          type="date"
          required
          aria-describedby={errorId}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="import-to" className={LABEL_CLASS}>
          Tanggal akhir
        </label>
        <input
          id="import-to"
          name="range_to"
          type="date"
          required
          aria-describedby={errorId}
          className={INPUT_CLASS}
        />
      </div>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-3">
        <button type="submit" disabled={pending} className={BUTTON_CLASS}>
          {pending ? "Mengirim..." : "Impor historis"}
        </button>
        <FormMessage state={state} id="impor-historis-galat" />
      </div>
      <p className="text-sm text-muted sm:col-span-3">
        Impor historis dijalankan terpisah dari polling harian. Maksimal 5 artikel per hari WIB,
        dipilih dari arsip sitemap sumber dan dibatasi rentang tanggal di atas.
      </p>
    </form>
  );
}
