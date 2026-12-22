"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Ringkasan" },
  { href: "/sumber", label: "Sumber" },
  { href: "/artikel", label: "Artikel" },
  { href: "/antrean", label: "Antrean" },
  { href: "/gagal", label: "Gagal" },
  { href: "/video", label: "Video" },
  { href: "/aktivitas", label: "Aktivitas" },
  { href: "/pengaturan", label: "Pengaturan" },
  { href: "/biaya", label: "Biaya" },
  { href: "/developer", label: "Developer API" },
] as const;

export function SectionNav() {
  const pathname = usePathname();

  return (
    <nav aria-label="Navigasi utama" className="-mb-px flex flex-wrap items-stretch gap-x-6 sm:gap-x-8">
      {LINKS.map((link) => {
        const active =
          link.href === "/"
            ? pathname === "/"
            : pathname === link.href || pathname.startsWith(`${link.href}/`);

        return (
          <Link
            key={link.href}
            href={link.href}
            aria-current={active ? "page" : undefined}
            className={`motion-safe-color inline-flex min-h-11 items-center border-b-[3px] px-1 pt-1 text-sm ${
              active
                ? "border-accent font-semibold text-ink active:text-accent-strong"
                : "border-transparent text-muted hover:border-rule-strong hover:text-ink active:text-accent"
            }`}
          >
            {link.label}
          </Link>
        );
      })}
    </nav>
  );
}
