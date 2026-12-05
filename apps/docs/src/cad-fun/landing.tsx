import type { ReactNode } from "react";
import { InstallGuide } from "@/cad-fun/install-guide";
import type { InstallRoutes } from "@/cad-fun/install-routes";
import { FeaturesSection } from "@/components/features-section";
import { Hero } from "@/components/hero-section";
import { SectionIntro } from "@/components/section-intro";
import { Button } from "@/components/ui/button";
import { features } from "@/lib/content";

/**
 * cad.fun's pages, as the hosted service's build renders them to plain HTML (apps/hosted/site.mjs): the
 * homepage's hero and Features, from the homepage's own components, told what differs, then the install
 * guide. Nothing here is a route of this site: texttocad.dev never serves them. The service wraps each in
 * its own header and footer, and gives the logo and the MCP server's address.
 */

// Where the features' pages are: the documentation of this site.
const DOCUMENTATION = "https://www.texttocad.dev";
// The features a model on cad.fun has: built there (or pushed there) and shown in the browser, and
// checked for manufacturing. Circuit boards, stress checks, drawings, renders, fabrication and robot
// descriptions run on a computer alone.
const HOSTED_FEATURES = ["parts", "checks"];

export const SIGN_IN = "/signin?next=%2Fhome";

export type CadFunPageProps = {
  /** The service's wordmark, as its pages' header shows it. */
  logo: ReactNode;
  /** The MCP server's address. */
  mcpUrl: string;
  routes: InstallRoutes;
};

/** The install guide under its title: `#install` on the landing page, the whole of `/install`. */
export function CadFunInstall({ mcpUrl, routes, page = false }: Omit<CadFunPageProps, "logo"> & { page?: boolean }) {
  const intro = "Coding agents get the text-to-cad plugin; chatbots connect to cad.fun's MCP server. Either way you sign in to cad.fun, and your account is made the first time.";
  return (
    <section id="install" aria-labelledby="install-title" className="scroll-mt-20 space-y-6 py-6">
      {page ? (
        <div>
          <h1 id="install-title" className="text-3xl font-semibold tracking-tight text-foreground">Connect your agent</h1>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">{intro}</p>
        </div>
      ) : (
        <SectionIntro section="install" title="Connect your agent" description={intro} />
      )}
      <InstallGuide routes={routes} mcpUrl={mcpUrl} />
    </section>
  );
}

/** `/install`: the guide alone, as wide as the landing page's sections. */
export function CadFunInstallPage(props: Omit<CadFunPageProps, "logo">) {
  return (
    <div className="mx-auto w-full max-w-[1200px] px-4 py-6 sm:px-6">
      <CadFunInstall {...props} page />
    </div>
  );
}

/** cad.fun's landing page, for a visitor not signed in. */
export function CadFunLanding({ logo, mcpUrl, routes }: CadFunPageProps) {
  return (
    <>
      <Hero
        title="cad.fun: CAD your agent builds, in your browser."
        // The logo is text until its art is drawn: it takes its size from here.
        wordmark={<div className="text-[clamp(4rem,16vw,9.5rem)] leading-none text-foreground">{logo}</div>}
        tagline={
          <>
            Design physical products with AI.{" "}
            <span className="text-brand-text">See every model in your browser.</span>
          </>
        }
        actions={
          <>
            <Button asChild size="lg" className="px-4">
              <a href={SIGN_IN}>Get started</a>
            </Button>
            <Button asChild size="lg" variant="outline" className="px-4">
              <a href="#install">Connect your agent</a>
            </Button>
          </>
        }
        install={null}
        gear={false}
      />
      <div className="mx-auto w-full max-w-[1200px] px-4 py-6 sm:px-6">
        <div className="min-w-0 space-y-2">
          <FeaturesSection
            intro="Your agent writes each model as a Python script. A chatbot builds it on cad.fun, on a machine of your account's own; a coding agent with the plugin builds it on your computer and pushes it here. Each model is kept in your account, opens in your browser, and is shared by a link when you choose."
            items={features.filter((feature) => HOSTED_FEATURES.includes(feature.id))}
            pageOrigin={DOCUMENTATION}
          />
          <CadFunInstall mcpUrl={mcpUrl} routes={routes} />
        </div>
      </div>
    </>
  );
}
