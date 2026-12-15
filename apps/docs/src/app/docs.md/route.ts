// /docs.md: /docs itself as Markdown, for an agent, with its links made absolute (each other page's is
// /docs/<page>.md, app/docs-md).
import { docMarkdown } from "@/lib/docs/source";

export const dynamic = "force-static";

export function GET() {
  return new Response(docMarkdown(""), {
    headers: { "content-type": "text/markdown; charset=utf-8" },
  });
}
