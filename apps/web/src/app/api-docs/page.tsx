import Link from "next/link";
import { Swagger } from "./swagger";

export default function ApiDocsPage() {
  return <main className="bg-white text-black">
    <header className="flex gap-4 p-4">
      <Link href="/developer" className="underline">Kelola API key</Link>
      <a href="/api-docs/openapi.json" className="underline">OpenAPI JSON</a>
    </header>
    <Swagger />
  </main>;
}
