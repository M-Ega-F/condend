import type { Metadata } from "next";
import Link from "next/link";

import { ErrorState, SectionHeader } from "@/components/page-states";
import { requireAdmin } from "@/lib/auth";
import { getSettings } from "@/lib/queries";

import { AiSettingsForm, AutomationSettingsForm, VideoSettingsForm } from "./forms";

export const metadata: Metadata = { title: "Pengaturan" };

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asString(value: unknown, fallback: string): string {
  return typeof value === "string" && value.trim() ? value : fallback;
}

function asNumber(value: unknown, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export default async function SettingsPage() {
  const { supabase } = await requireAdmin();
  const result = await getSettings(supabase);

  if (!result.ok) {
    return (
      <ErrorState
        title="Pengaturan gagal dimuat"
        message={result.message}
        hint="Pastikan migrasi Supabase sudah diterapkan dan email Anda ada di daftar admin."
        retryHref="/pengaturan"
      />
    );
  }

  const values = result.data;
  const ai = asRecord(values.ai);
  const video = asRecord(values.video);
  const whatsapp = asRecord(values.whatsapp);

  return (
    <>
      <h1 className="font-serif text-4xl font-medium text-ink sm:text-5xl">Pengaturan</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-ink">
        Nilai yang dibaca worker dan dashboard saat memproses konten. Perubahan berlaku pada job
        berikutnya yang diklaim, bukan job yang sedang berjalan.
      </p>

      <section aria-labelledby="pengaturan-ai" className="mt-10">
        <SectionHeader id="pengaturan-ai" title="Pengaturan AI" />
        <AiSettingsForm
          textModel={asString(ai.text_model, "gemini-2.5-flash")}
          promptVersion={asString(ai.prompt_version, "v1")}
          imageProvider={asString(ai.image_provider, "workers_ai")}
          language={asString(values.language, "id")}
          tone={asString(values.tone, "informatif")}
          approvalRequired={values.approval_required !== false}
        />
      </section>

      <section aria-labelledby="pengaturan-video" className="mt-12 border-t border-rule pt-8">
        <SectionHeader id="pengaturan-video" title="Pengaturan video" />
        <VideoSettingsForm
          durationMin={asNumber(video.duration_min_seconds, 45)}
          durationMax={asNumber(video.duration_max_seconds, 90)}
          scenesMin={asNumber(video.scenes_min, 3)}
          scenesMax={asNumber(video.scenes_max, 6)}
          retentionDays={asNumber(values.retention_days, 3)}
          defaultMode={asString(values.default_production_mode, "auto")}
        />
      </section>

      <section aria-labelledby="pengaturan-otomatisasi" className="mt-12 border-t border-rule pt-8">
        <SectionHeader id="pengaturan-otomatisasi" title="WhatsApp dan retensi R2" />
        <AutomationSettingsForm
          enabled={whatsapp.enabled === true}
          numbers={Array.isArray(whatsapp.numbers) ? whatsapp.numbers.filter((n): n is string => typeof n === "string") : []}
          autoDelete={values.r2_auto_delete === true}
        />
      </section>

      <p className="mt-10 border-t border-rule pt-6 text-sm text-muted">
        Batas kuota, batas video harian, dan kill switch ada di halaman{" "}
        <Link
          href="/biaya"
          className="motion-safe-color font-medium text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink active:text-accent"
        >
          Biaya dan kuota
        </Link>
        .
      </p>
    </>
  );
}
