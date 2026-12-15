import type { Metadata } from "next";
import { ConnectScript } from "@/cad-fun/connect-script";
import { ConnectGuidePage } from "@/cad-fun/install-guide";
import { siteGuide } from "@/cad-fun/site-guide";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";

export const metadata: Metadata = {
  title: "Connect your agent",
  description:
    "Connect your agent to text-to-cad and cad.fun: the plugin for coding agents, app by app, the one-line install for any agent, and the cad.fun connector for chat apps.",
  alternates: { canonical: "/install" },
};

/** `/install`: the connect guide, every agent app a part of it at its own address (`/install#<app>`), where the
 * homepage's "How to connect?" leads without script. The install guide of the documentation (`/docs/install`) is the
 * repository's own page, with updating and removing. */
export default function InstallPage() {
  const { guide, routes } = siteGuide();
  return (
    <main className="min-h-screen bg-background text-foreground">
      <SiteHeader />
      <ConnectGuidePage guide={guide} routes={routes} />
      <SiteFooter />
      <ConnectScript />
    </main>
  );
}
