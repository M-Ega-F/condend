import { formatLongDate, formatShortDate } from "@/lib/format";
import { Brand, DoubleRule } from "./brand";
import { SectionNav } from "./section-nav";
import { ThemeToggle } from "./theme-toggle";

export function Masthead() {
  const today = new Date();

  return (
    <header className="border-b border-rule bg-paper">
      <div className="mx-auto w-full max-w-6xl px-5 sm:px-8">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-0 border-b border-rule py-0.5 text-sm text-muted">
          <p>
            <span className="sm:hidden">{formatShortDate(today)}</span>
            <span className="hidden sm:inline">{formatLongDate(today)}</span>
          </p>
          <div className="flex items-center gap-4">
            <ThemeToggle />
            <form action="/auth/signout" method="post">
              <button
                type="submit"
                className="motion-safe-color inline-flex min-h-11 min-w-11 items-center justify-center text-sm text-muted underline-offset-4 hover:text-ink hover:underline active:text-accent"
              >
                Keluar
              </button>
            </form>
          </div>
        </div>

        <div className="pt-4 pb-4">
          <Brand href="/" />
          <p className="mt-1 text-sm text-muted">Meja produksi video dari RSS</p>
        </div>

        <DoubleRule />
        <SectionNav />
      </div>
    </header>
  );
}

export function DashboardFooter({ email }: { email: string | null }) {
  return (
    <footer className="mt-16 border-t border-ink">
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-x-6 gap-y-1 px-5 py-5 text-sm text-muted sm:px-8">
        <p>Condend: antrean, ingestion RSS, mesin konten AI, pipeline media, mode semi auto, dan operasi andal.</p>
        {email ? (
          <p className="min-w-0 break-all">
            Masuk sebagai <span className="text-ink">{email}</span>
          </p>
        ) : null}
      </div>
    </footer>
  );
}
