"use client";

const STORAGE_KEY = "condend-theme";

export function ThemeToggle() {
  function toggle() {
    const root = document.documentElement;
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Storage can be blocked; the theme still applies for this page view.
    }
  }

  return (
    <button
      type="button"
      onClick={toggle}
      className="motion-safe-color inline-flex min-h-11 min-w-11 items-center justify-center text-sm text-muted underline-offset-4 hover:text-ink hover:underline active:text-accent"
    >
      <span className="theme-label-light">Mode gelap</span>
      <span className="theme-label-dark">Mode terang</span>
    </button>
  );
}
