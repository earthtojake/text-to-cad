// A page of the documentation as Markdown, for an agent, with its links made absolute. The build writes each as
// docs-md/<page>.md, and scripts/markdown-pages.mjs moves it to its address beside the page, /docs/<page>.md.
// /docs itself is /docs.md (app/docs.md).
import { docPages } from "@/lib/docs/nav";
import { docMarkdown } from "@/lib/docs/source";

export const dynamic = "force-static";
export const dynamicParams = false;

type Params = { slug: string[] };

// Each page's slug, its last segment ending `.md`: a file of its own, beside a section's own page's
// (reference.md beside reference/).
export function generateStaticParams(): Params[] {
  return docPages.filter((page) => page.slug).map((page) => ({ slug: `${page.slug}.md`.split("/") }));
}

export async function GET(_request: Request, { params }: { params: Promise<Params> }) {
  const slug = (await params).slug.join("/").replace(/\.md$/, "");
  return new Response(docMarkdown(slug), {
    headers: { "content-type": "text/markdown; charset=utf-8" },
  });
}
