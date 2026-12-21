import type { ReactNode } from "react";

export function ErrorState({
  title,
  message,
  hint,
  retryHref,
}: {
  title: string;
  message: string;
  hint?: string;
  retryHref: string;
}) {
  return (
    <div role="alert" className="border-t-2 border-accent bg-surface px-5 py-6 sm:px-6">
      <h1 className="font-serif text-3xl font-medium text-ink">{title}</h1>
      <p className="mt-2 break-words text-ink">{message}</p>
      {hint ? <p className="mt-2 text-sm text-muted">{hint}</p> : null}
      <a
        href={retryHref}
        className="motion-safe-color mt-4 inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4 hover:text-ink active:text-accent-strong"
      >
        Muat ulang halaman
      </a>
    </div>
  );
}

export function EmptyBlock({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="border-b border-rule py-5">
      <p className="font-medium text-ink">{title}</p>
      <div className="mt-1 max-w-2xl text-sm leading-relaxed text-muted">{children}</div>
    </div>
  );
}

export function SectionHeader({
  id,
  title,
  action,
}: {
  id?: string;
  title: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-4 border-b border-ink pb-2">
      <h2 id={id} className="font-serif text-2xl font-medium text-ink">
        {title}
      </h2>
      {action}
    </div>
  );
}
