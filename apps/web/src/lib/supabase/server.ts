import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";

import { getSupabaseEnv } from "./config";

export async function createServerSupabase() {
  // Read cookies before the env check so every caller opts into dynamic rendering.
  const cookieStore = await cookies();
  const env = getSupabaseEnv();
  if (!env) {
    return null;
  }

  return createServerClient(env.url, env.key, {
    cookies: {
      getAll() {
        return cookieStore.getAll();
      },
      setAll(cookiesToSet) {
        try {
          cookiesToSet.forEach(({ name, value, options }) => {
            cookieStore.set(name, value, options);
          });
        } catch {
          // Server Components cannot write cookies during render.
          // src/proxy.ts refreshes the session before the page renders.
        }
      },
    },
  });
}
