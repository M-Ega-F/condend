import Link from "next/link";

export function Brand({
  href,
  size = "lg",
}: {
  href?: string;
  size?: "lg" | "md";
}) {
  const className =
    size === "lg"
      ? "font-serif text-4xl font-semibold tracking-tight text-ink sm:text-5xl"
      : "font-serif text-2xl font-semibold tracking-tight text-ink";

  if (href) {
    return (
      <Link
        href={href}
        className={`motion-safe-color inline-flex min-h-11 items-center hover:text-accent active:text-accent-strong ${className}`}
      >
        Condend
      </Link>
    );
  }

  return <span className={`inline-flex min-h-11 items-center ${className}`}>Condend</span>;
}

export function DoubleRule({ className = "" }: { className?: string }) {
  return (
    <div aria-hidden="true" className={className}>
      <div className="border-t-[3px] border-ink" />
      <div className="mt-[3px] border-t border-ink" />
    </div>
  );
}
