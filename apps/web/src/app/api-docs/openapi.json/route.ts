import { openapi } from "@/lib/public-api/openapi";

export function GET() {
  return Response.json(openapi);
}
