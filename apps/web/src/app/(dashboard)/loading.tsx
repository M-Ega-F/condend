export default function DashboardLoading() {
  return (
    <div role="status" aria-live="polite">
      <p className="text-sm text-muted">Memuat data dari Supabase...</p>
      <div aria-hidden="true" className="mt-6 max-w-3xl space-y-4">
        <div className="h-10 w-3/4 bg-rule" />
        <div className="h-4 w-full bg-rule" />
        <div className="h-4 w-5/6 bg-rule" />
      </div>
    </div>
  );
}
