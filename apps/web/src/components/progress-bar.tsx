export function ProgressBar({ value, label }: { value: number; label: string }) {
  const clamped = Math.max(0, Math.min(100, Math.round(value)));

  return (
    <div className="flex items-center gap-3">
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={clamped}
        className="h-2 min-w-0 flex-1 border border-rule-strong bg-surface"
      >
        <div className="h-full bg-ink" style={{ width: `${clamped}%` }} />
      </div>
      <span className="w-10 shrink-0 text-right text-sm tabular-nums text-ink">{clamped}%</span>
    </div>
  );
}
