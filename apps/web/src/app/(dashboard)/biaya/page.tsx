import type { Metadata } from "next";

import { EmptyBlock, ErrorState, SectionHeader } from "@/components/page-states";
import { ProgressBar } from "@/components/progress-bar";
import { requireAdmin } from "@/lib/auth";
import { formatUnits } from "@/lib/format";
import { providerLabel, USAGE_TYPE_LABEL } from "@/lib/labels";
import { getUsageData } from "@/lib/queries";

import { toggleKillSwitchAction } from "../actions";
import { QuotaForm } from "./quota-form";

export const metadata: Metadata = { title: "Biaya dan kuota" };

const QUIET_BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-rule-strong bg-surface px-4 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent";
const ACCENT_BUTTON_CLASS =
  "motion-safe-color inline-flex min-h-11 items-center justify-center rounded-[3px] border border-accent bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink hover:border-accent-strong hover:bg-accent-strong active:border-ink active:bg-ink active:text-paper";

export default async function CostUsagePage() {
  const { supabase } = await requireAdmin();
  const result = await getUsageData(supabase);

  if (!result.ok) {
    return (
      <ErrorState
        title="Biaya dan kuota gagal dimuat"
        message={result.message}
        hint="Pastikan migrasi Supabase sudah diterapkan dan koneksi database berjalan."
        retryHref="/biaya"
      />
    );
  }

  const { groups, killSwitch, dailyCap, completedToday, quotaLimits } = result.data;
  const progressValue = dailyCap > 0 ? Math.min(100, (completedToday / dailyCap) * 100) : 0;

  return (
    <>
      <h1 className="font-serif text-4xl font-medium text-ink sm:text-5xl">Biaya dan kuota</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-ink">
        Pemakaian layanan free tier yang dicatat worker, batas harian, dan kill switch produksi.
        Angka di bawah berasal dari catatan pemakaian nyata, bukan perkiraan dashboard.
      </p>

      <section
        aria-labelledby="kill-switch"
        className={`mt-8 border-y py-5 ${killSwitch ? "border-accent" : "border-ink"}`}
      >
        <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4">
          <div className="min-w-0 max-w-2xl">
            <h2 id="kill-switch" className="text-sm font-semibold text-ink">
              Kill switch produksi
            </h2>
            <p className="mt-1 text-sm leading-relaxed text-muted">
              Saat aktif, worker berhenti mengklaim job baru dan job yang sedang berjalan
              dikembalikan ke antrean dengan jeda panjang. Render yang sedang jalan juga tidak
              dimulai ulang sampai kill switch dimatikan.
            </p>
            <p
              role="status"
              className={`mt-2 text-sm font-medium ${killSwitch ? "text-accent" : "text-ok"}`}
            >
              {killSwitch
                ? "Kill switch aktif: produksi berhenti."
                : "Kill switch mati: produksi berjalan."}
            </p>
          </div>
          <form action={toggleKillSwitchAction}>
            <input type="hidden" name="next" value={killSwitch ? "0" : "1"} />
            <button
              type="submit"
              className={killSwitch ? QUIET_BUTTON_CLASS : ACCENT_BUTTON_CLASS}
            >
              {killSwitch ? "Matikan kill switch" : "Aktifkan kill switch"}
            </button>
          </form>
        </div>
      </section>

      <section aria-labelledby="produksi-harian" className="mt-8 max-w-2xl">
        <SectionHeader id="produksi-harian" title="Produksi hari ini" />
        <p className="mt-2 text-sm text-muted">
          <span className="tabular-nums text-ink">{completedToday}</span> video selesai dari batas{" "}
          <span className="tabular-nums text-ink">{dailyCap || "tanpa batas"}</span>.
        </p>
        <div className="mt-2">
          <ProgressBar value={progressValue} label="Produksi video hari ini terhadap batas" />
        </div>
      </section>

      <section aria-labelledby="pemakaian-provider" className="mt-12">
        <SectionHeader id="pemakaian-provider" title="Pemakaian provider" />
        <p className="mt-2 max-w-2xl text-sm text-muted">
          Dikelompokkan per layanan dan jenis pemakaian, 30 hari terakhir. Satuan mengikuti yang
          dicatat worker (request, gambar, karakter, detik render).
        </p>
        {groups.length === 0 ? (
          <EmptyBlock title="Belum ada catatan pemakaian.">
            Catatan muncul setelah worker memakai Gemini, menghasilkan gambar, membuat suara, atau
            merender video.
          </EmptyBlock>
        ) : (
          <ul className="mt-4 divide-y divide-rule">
            {groups.map((group) => (
              <li key={`${group.provider}|${group.usageType}`} className="py-4">
                <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                  <p className="text-ink">
                    <span className="font-medium">{providerLabel(group.provider)}</span>{" "}
                    <span className="text-muted">
                      {USAGE_TYPE_LABEL[group.usageType] ?? group.usageType}
                    </span>
                  </p>
                  <p className="text-xs text-muted">satuan {group.unitLabel}</p>
                </div>
                <dl className="mt-2 grid grid-cols-3 gap-x-4 text-sm">
                  <div>
                    <dt className="text-xs text-muted">Hari ini</dt>
                    <dd className="tabular-nums text-ink">{formatUnits(group.periods.today)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-muted">7 hari</dt>
                    <dd className="tabular-nums text-ink">{formatUnits(group.periods.week)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-muted">30 hari</dt>
                    <dd className="tabular-nums text-ink">{formatUnits(group.periods.month)}</dd>
                  </div>
                </dl>
                {group.estimatedCostUsd > 0 ? (
                  <p className="mt-1 text-xs text-muted">
                    Estimasi biaya{" "}
                    <span className="tabular-nums text-ink">
                      USD {group.estimatedCostUsd.toFixed(2)}
                    </span>
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="batas-kuota" className="mt-12 border-t border-rule pt-8">
        <SectionHeader id="batas-kuota" title="Batas kuota" />
        <p className="mt-2 max-w-2xl text-sm text-muted">
          Worker memakai nilai ini untuk berhenti sebelum kuota free tier habis. Batas 0 berarti
          tidak dibatasi.
        </p>
        <QuotaForm
          dailyCap={dailyCap}
          geminiLimit={quotaLimits.gemini?.daily_request_limit ?? 200}
          imageLimit={quotaLimits.workers_ai?.daily_image_limit ?? 60}
          ttsLimit={quotaLimits.tts?.daily_character_limit ?? 60000}
          r2Gb={quotaLimits.r2?.max_storage_gb ?? 10}
        />
      </section>
    </>
  );
}
