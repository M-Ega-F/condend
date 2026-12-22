"use client";

import { useActionState } from "react";

import type { ActionState } from "@/lib/action-state";

import { saveQuotaAction } from "../actions";

const INPUT_CLASS =
  "mt-1.5 block min-h-11 w-full rounded-[3px] border border-rule-strong bg-surface px-3 py-2 text-base text-ink placeholder:text-muted hover:border-ink focus:border-ink disabled:cursor-not-allowed disabled:opacity-60";
const LABEL_CLASS = "block text-sm font-medium text-ink";
const HINT_CLASS = "mt-1 text-xs leading-relaxed text-muted";
const BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-accent bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink hover:border-accent-strong hover:bg-accent-strong active:border-ink active:bg-ink active:text-paper disabled:cursor-not-allowed disabled:border-rule-strong disabled:bg-surface disabled:text-muted";

export function QuotaForm({
  dailyCap,
  geminiLimit,
  imageLimit,
  ttsLimit,
  r2Gb,
}: {
  dailyCap: number;
  geminiLimit: number;
  imageLimit: number;
  ttsLimit: number;
  r2Gb: number;
}) {
  const [state, formAction, pending] = useActionState<ActionState, FormData>(saveQuotaAction, null);
  const errorId = state && !state.ok ? "batas-kuota-galat" : undefined;

  return (
    <form action={formAction} className="mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      <div>
        <label htmlFor="quota-daily-video" className={LABEL_CLASS}>
          Batas video harian
        </label>
        <input
          id="quota-daily-video"
          name="daily_video_cap"
          type="number"
          inputMode="numeric"
          min={0}
          max={100}
          required
          defaultValue={dailyCap}
          aria-describedby={errorId}
          className={INPUT_CLASS}
        />
        <p className={HINT_CLASS}>0 berarti tanpa batas. Worker berhenti mengklaim job saat tercapai.</p>
      </div>
      <div>
        <label htmlFor="quota-gemini" className={LABEL_CLASS}>
          Gemini request per hari
        </label>
        <input
          id="quota-gemini"
          name="gemini_daily_request_limit"
          type="number"
          inputMode="numeric"
          min={0}
          required
          defaultValue={geminiLimit}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="quota-images" className={LABEL_CLASS}>
          Gambar Workers AI per hari
        </label>
        <input
          id="quota-images"
          name="workers_ai_daily_image_limit"
          type="number"
          inputMode="numeric"
          min={0}
          required
          defaultValue={imageLimit}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="quota-tts" className={LABEL_CLASS}>
          Karakter TTS per hari
        </label>
        <input
          id="quota-tts"
          name="tts_daily_character_limit"
          type="number"
          inputMode="numeric"
          min={0}
          required
          defaultValue={ttsLimit}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="quota-r2" className={LABEL_CLASS}>
          Maksimal storage R2 (GB)
        </label>
        <input
          id="quota-r2"
          name="r2_max_storage_gb"
          type="number"
          inputMode="decimal"
          min={0}
          step="0.5"
          required
          defaultValue={r2Gb}
          className={INPUT_CLASS}
        />
      </div>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2 lg:col-span-3">
        <button type="submit" disabled={pending} className={BUTTON_CLASS}>
          {pending ? "Menyimpan..." : "Simpan batas kuota"}
        </button>
        {state ? (
          <p
            id="batas-kuota-galat"
            role="alert"
            className={`text-sm font-medium ${state.ok ? "text-ok" : "text-accent"}`}
          >
            {state.message}
          </p>
        ) : null}
      </div>
    </form>
  );
}
