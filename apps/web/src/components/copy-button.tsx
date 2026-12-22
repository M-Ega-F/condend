"use client";

import { useEffect, useRef, useState } from "react";

type CopyState = "idle" | "copied" | "error";

export function CopyButton({ text, label = "Salin" }: { text: string; label?: string }) {
  const [state, setState] = useState<CopyState>("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (timer.current) {
        clearTimeout(timer.current);
      }
    };
  }, []);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("error");
    }
    if (timer.current) {
      clearTimeout(timer.current);
    }
    timer.current = setTimeout(() => setState("idle"), 2500);
  }

  return (
    <button
      type="button"
      onClick={copy}
      className="motion-safe-color inline-flex min-h-11 items-center rounded-[3px] border border-rule-strong bg-surface px-3 py-2 text-sm font-medium text-ink hover:border-ink active:border-accent active:text-accent"
    >
      {state === "copied" ? "Tersalin" : state === "error" ? "Gagal menyalin, pilih teks manual" : label}
      <span aria-live="polite" className="sr-only">
        {state === "copied" ? "Teks tersalin ke clipboard." : ""}
        {state === "error" ? "Penyalinan gagal." : ""}
      </span>
    </button>
  );
}
