import { readFile } from "node:fs/promises";
import path from "node:path";

export const runtime = "nodejs";
export async function GET(_: Request, { params }: { params: Promise<{ name: string }> }) {
  const { name } = await params;
  if (name !== "swagger-ui-bundle.js" && name !== "swagger-ui.css") return new Response(null, { status: 404 });
  const file = path.join(process.cwd(), "node_modules", "swagger-ui-dist", name);
  const bytes = await readFile(file);
  return new Response(new Uint8Array(bytes), { headers: {
    "Content-Type": name.endsWith(".js") ? "text/javascript; charset=utf-8" : "text/css; charset=utf-8",
    "X-Content-Type-Options": "nosniff",
  } });
}
