"use client";

import { useActionState } from "react";

import type { ActionState } from "@/lib/action-state";

import {
  saveAiSettingsAction,
  saveAutomationSettingsAction,
  saveVideoSettingsAction,
} from "../actions";

const INPUT_CLASS =
  "mt-1.5 block min-h-11 w-full rounded-[3px] border border-rule-strong bg-surface px-3 py-2 text-base text-ink placeholder:text-muted hover:border-ink focus:border-ink disabled:cursor-not-allowed disabled:opacity-60";
const LABEL_CLASS = "block text-sm font-medium text-ink";
const HINT_CLASS = "mt-1 text-xs leading-relaxed text-muted";
const BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-accent bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink hover:border-accent-strong hover:bg-accent-strong active:border-ink active:bg-ink active:text-paper disabled:cursor-not-allowed disabled:border-rule-strong disabled:bg-surface disabled:text-muted";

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

export function AutomationSettingsForm({
  enabled,
  numbers,
  autoDelete,
}: {
  enabled: boolean;
  numbers: string[];
  autoDelete: boolean;
}) {
  const [state, action, pending] = useActionState<ActionState, FormData>(
    saveAutomationSettingsAction,
    null,
  );
  return (
    <form action={action} className="mt-4 grid gap-4">
      <label className="flex items-center gap-3 text-sm text-ink">
        <input type="checkbox" name="whatsapp_enabled" value="1" defaultChecked={enabled} />
        Aktifkan notifikasi dan approval WhatsApp
      </label>
      <div>
        <label htmlFor="whatsapp-numbers" className={LABEL_CLASS}>Nomor WhatsApp</label>
        <textarea
          id="whatsapp-numbers"
          name="whatsapp_numbers"
          rows={4}
          defaultValue={numbers.join("\n")}
          className={INPUT_CLASS}
          placeholder="628123456789"
        />
        <p className={HINT_CLASS}>Satu nomor internasional per baris. Semua nomor menerima notifikasi dan boleh approve.</p>
      </div>
      <label className="flex items-center gap-3 text-sm text-ink">
        <input type="checkbox" name="r2_auto_delete" value="1" defaultChecked={autoDelete} />
        Hapus semua objek R2 berumur 24 jam
      </label>
      <p className={HINT_CLASS}>Termasuk media aktif. Tautan terhapus dapat berhenti berfungsi. Saat nonaktif, retensi video lama tetap berlaku.</p>
      <div>
        <button type="submit" disabled={pending} className={BUTTON_CLASS}>
          {pending ? "Menyimpan..." : "Simpan otomatisasi"}
        </button>
      </div>
      <FormMessage state={state} id="otomatisasi-galat" />
    </form>
  );
}

export function AiSettingsForm({
  textModel,
  promptVersion,
  imageProvider,
  language,
  tone,
  approvalRequired,
}: {
  textModel: string;
  promptVersion: string;
  imageProvider: string;
  language: string;
  tone: string;
  approvalRequired: boolean;
}) {
  const [state, formAction, pending] = useActionState<ActionState, FormData>(
    saveAiSettingsAction,
    null,
  );
  const errorId = state && !state.ok ? "pengaturan-ai-galat" : undefined;

  return (
    <form action={formAction} className="mt-4 grid gap-5 sm:grid-cols-2">
      <div>
        <label htmlFor="ai-text-model" className={LABEL_CLASS}>
          Model teks Gemini
        </label>
        <input
          id="ai-text-model"
          name="text_model"
          type="text"
          required
          defaultValue={textModel}
          placeholder="gemini-2.5-flash"
          aria-describedby={errorId}
          className={INPUT_CLASS}
        />
        <p className={HINT_CLASS}>Dipakai worker untuk analisis, script, dan storyboard.</p>
      </div>
      <div>
        <label htmlFor="ai-prompt-version" className={LABEL_CLASS}>
          Versi prompt
        </label>
        <input
          id="ai-prompt-version"
          name="prompt_version"
          type="text"
          required
          defaultValue={promptVersion}
          placeholder="v1"
          aria-describedby={errorId}
          className={INPUT_CLASS}
        />
        <p className={HINT_CLASS}>Folder prompt di repositori, misalnya v1.</p>
      </div>
      <div>
        <label htmlFor="ai-image-provider" className={LABEL_CLASS}>
          Penyedia gambar
        </label>
        <select
          id="ai-image-provider"
          name="image_provider"
          defaultValue={imageProvider || "workers_ai"}
          className={INPUT_CLASS}
        >
          <option value="workers_ai">Cloudflare Workers AI (FLUX)</option>
          <option value="none">Tanpa gambar AI (mode klip manual)</option>
        </select>
        <p className={HINT_CLASS}>AI Horde digunakan sebagai cadangan jika Cloudflare gagal.</p>
      </div>
      <div>
        <label htmlFor="ai-language" className={LABEL_CLASS}>
          Bahasa konten
        </label>
        <select id="ai-language" name="language" defaultValue={language} className={INPUT_CLASS}>
          <option value="id">Indonesia</option>
          <option value="en">Inggris</option>
        </select>
      </div>
      <div>
        <label htmlFor="ai-tone" className={LABEL_CLASS}>
          Tone
        </label>
        <input
          id="ai-tone"
          name="tone"
          type="text"
          defaultValue={tone}
          placeholder="informatif"
          className={INPUT_CLASS}
        />
      </div>
      <div className="flex items-center gap-3 sm:col-span-2">
        <input
          id="ai-approval-required"
          name="auto_approve"
          type="checkbox"
          value="1"
          defaultChecked={!approvalRequired}
          className="size-5 rounded-[3px] border border-rule-strong accent-[var(--accent)]"
        />
        <label htmlFor="ai-approval-required" className="text-sm text-ink">
          Setujui semua script baru secara otomatis
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
        <button type="submit" disabled={pending} className={BUTTON_CLASS}>
          {pending ? "Menyimpan..." : "Simpan pengaturan AI"}
        </button>
        <FormMessage state={state} id="pengaturan-ai-galat" />
      </div>
    </form>
  );
}

export function VideoSettingsForm({
  durationMin,
  durationMax,
  scenesMin,
  scenesMax,
  retentionDays,
  defaultMode,
}: {
  durationMin: number;
  durationMax: number;
  scenesMin: number;
  scenesMax: number;
  retentionDays: number;
  defaultMode: string;
}) {
  const [state, formAction, pending] = useActionState<ActionState, FormData>(
    saveVideoSettingsAction,
    null,
  );
  const errorId = state && !state.ok ? "pengaturan-video-galat" : undefined;

  return (
    <form action={formAction} className="mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      <div>
        <label htmlFor="video-duration-min" className={LABEL_CLASS}>
          Durasi minimal (detik)
        </label>
        <input
          id="video-duration-min"
          name="duration_min_seconds"
          type="number"
          inputMode="numeric"
          min={10}
          max={180}
          required
          defaultValue={durationMin}
          aria-describedby={errorId}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="video-duration-max" className={LABEL_CLASS}>
          Durasi maksimal (detik)
        </label>
        <input
          id="video-duration-max"
          name="duration_max_seconds"
          type="number"
          inputMode="numeric"
          min={10}
          max={180}
          required
          defaultValue={durationMax}
          aria-describedby={errorId}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="video-scenes-min" className={LABEL_CLASS}>
          Scene minimal
        </label>
        <input
          id="video-scenes-min"
          name="scenes_min"
          type="number"
          inputMode="numeric"
          min={3}
          max={12}
          required
          defaultValue={scenesMin}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="video-scenes-max" className={LABEL_CLASS}>
          Scene maksimal
        </label>
        <input
          id="video-scenes-max"
          name="scenes_max"
          type="number"
          inputMode="numeric"
          min={3}
          max={12}
          required
          defaultValue={scenesMax}
          className={INPUT_CLASS}
        />
      </div>
      <div>
        <label htmlFor="video-retention" className={LABEL_CLASS}>
          Retensi file video (hari)
        </label>
        <input
          id="video-retention"
          name="retention_days"
          type="number"
          inputMode="numeric"
          min={1}
          max={365}
          required
          defaultValue={retentionDays}
          className={INPUT_CLASS}
        />
        <p className={HINT_CLASS}>Metadata tetap tersimpan setelah file dihapus.</p>
      </div>
      <div>
        <label htmlFor="video-default-mode" className={LABEL_CLASS}>
          Mode produksi default
        </label>
        <select
          id="video-default-mode"
          name="default_production_mode"
          defaultValue={defaultMode}
          className={INPUT_CLASS}
        >
          <option value="auto">Full Auto</option>
          <option value="manual_clips">Semi Auto (klip manual)</option>
        </select>
      </div>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2 lg:col-span-3">
        <button type="submit" disabled={pending} className={BUTTON_CLASS}>
          {pending ? "Menyimpan..." : "Simpan pengaturan video"}
        </button>
        <FormMessage state={state} id="pengaturan-video-galat" />
      </div>
    </form>
  );
}
