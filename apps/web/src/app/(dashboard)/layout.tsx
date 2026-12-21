import type { ReactNode } from "react";

import { DashboardFooter, Masthead } from "@/components/masthead";
import { requireAdmin } from "@/lib/auth";

export default async function DashboardLayout({ children }: { children: ReactNode }) {
  const { email } = await requireAdmin();

  return (
    <div className="flex flex-1 flex-col">
      <Masthead />
      <main id="konten" tabIndex={-1} className="mx-auto w-full max-w-6xl flex-1 px-5 py-8 sm:px-8 sm:py-12">
        {children}
      </main>
      <DashboardFooter email={email} />
    </div>
  );
}
