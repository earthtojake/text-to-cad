import type { ConnectGuide } from "@cad/core/connect";
import { ConnectTabs } from "@/cad-fun/connect";
import { FeaturesSection } from "@/components/features-section";

/**
 * cad.fun's landing page, as the hosted service's build renders it to plain HTML (apps/hosted/site/render.mjs): the hero,
 * which is the whole first screen -- the logo, alive, one line saying what cad.fun is, and the agent apps as tabs,
 * each with its one action (`ConnectTabs`) -- then the homepage's Features, every one, from the homepage's own
 * component. Nothing here is a route of this site: texttocad.dev never serves it. The service wraps it in its own
 * header and footer, gives the guide (`connect-guide.ts`'s, made from docs/install.md and the MCP server's address)
 * and the logo's drawing (apps/hosted/site/brand/), and loads the page's script (`client.ts`).
 */

// Where the features' pages are: the documentation of this site.
const DOCUMENTATION = "https://www.texttocad.dev";

/** The hero's logo: the word building itself and then moving (apps/hosted/site/brand/cadfun-word-animated.svg), the
 * drawing itself, in the page, so its script can lean it and build it again. */
export type HeroArt = string;

export type CadFunLandingProps = { guide: ConnectGuide; art: HeroArt };

// The word CAD.FUN, sized by its height: 72px on a phone, 140px from 768px wide and 180px from 1024px. It builds
// itself as the page loads and keeps moving; the page's script (`[data-logo]`) leans it toward the pointer and
// builds it again when pressed. A reader who prefers less motion is shown the still drawing in its place. The
// page's `h1` says its words.
function Logo({ art }: { art: HeroArt }) {
  return (
    <div data-logo="" aria-hidden="true" className="h-[72px] shrink-0 select-none md:h-[140px] lg:h-[180px]">
      <div className="h-full motion-reduce:hidden *:block *:h-full *:w-auto *:overflow-visible" dangerouslySetInnerHTML={{ __html: art }} />
      {/* eslint-disable-next-line @next/next/no-img-element -- a file of the service that renders this, not this site's */}
      <img src="/brand/cadfun-word.svg" width={763} height={180} alt="" loading="lazy" className="hidden h-full w-auto motion-reduce:block" />
    </div>
  );
}

/** The hero: the screen under the header, its content a third of the spare height down. */
export function CadFunHero({ guide, art }: CadFunLandingProps) {
  return (
    <section className="flex min-h-[calc(100svh-3.5rem)] flex-col items-center px-4 pt-[clamp(1.5rem,calc((100svh_-_30rem)*0.3),8.5rem)] pb-10 text-center sm:px-6">
      <h1 className="sr-only">cad.fun: design physical products with AI.</h1>
      <Logo art={art} />
      <p className="mt-[clamp(0.75rem,2.4svh,1.5rem)] text-base text-muted-foreground sm:text-lg">Design physical products with AI</p>
      <div className="mt-[clamp(1.25rem,4svh,2.25rem)] flex w-full justify-center">
        <ConnectTabs guide={guide} />
      </div>
    </section>
  );
}

/** cad.fun's landing page, for a visitor not signed in. */
export function CadFunLanding({ guide, art }: CadFunLandingProps) {
  return (
    <>
      <CadFunHero guide={guide} art={art} />
      <div className="mx-auto w-full max-w-[1200px] px-4 pt-2 pb-10 sm:px-6">
        <FeaturesSection
          intro="With the text-to-cad plugin, your coding agent does all of this on your computer and pushes its models to your account on cad.fun, where they open in your browser and are shared by a link when you choose. A chat app with the connector builds parts on cad.fun itself, and checks whether they can be made."
          pageOrigin={DOCUMENTATION}
        />
      </div>
    </>
  );
}
