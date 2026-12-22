import { handleApi } from "@/lib/public-api/router";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
type Context = { params: Promise<{ path: string[] }> };
async function handle(request: Request, { params }: Context) {
  return handleApi(request, (await params).path);
}
export { handle as GET, handle as POST, handle as PATCH, handle as DELETE };
