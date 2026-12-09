import type { ReactNode } from "react";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";

// A plain legal page, for the documents of the software a person installs (its privacy notice, which every release's
// telemetry notice links, and its terms): prose rendered on the server, under the site's header and over its footer,
// so a person or an automated reviewer reads it without running the site's scripts. The site's own Terms and Privacy
// Policy are the service's pages, /terms and /privacy.
export function LegalPage({
  title,
  updated,
  children,
}: {
  title: string;
  updated: string;
  children: ReactNode;
}) {
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <SiteHeader />
      <main className="mx-auto w-full max-w-2xl flex-1 px-6 pt-10 pb-16">
        <h1 className="text-3xl font-medium tracking-tight">{title}</h1>
        <p className="mt-2 text-sm text-muted-foreground">Last updated {updated}</p>
        <div className="mt-8 space-y-8">{children}</div>
      </main>
      <SiteFooter />
    </div>
  );
}

export function LegalSection({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section>
      {title ? <h2 className="text-lg font-medium">{title}</h2> : null}
      <div className="mt-2 space-y-3 leading-7 text-muted-foreground [&_li]:mt-1 [&_strong]:text-foreground [&_ul]:list-disc [&_ul]:pl-5">
        {children}
      </div>
    </section>
  );
}

export function IssuesLink() {
  return (
    <a
      className="underline underline-offset-4 hover:text-foreground"
      href="https://github.com/earthtojake/text-to-cad/issues"
    >
      github.com/earthtojake/text-to-cad/issues
    </a>
  );
}
