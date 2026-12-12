import { ChevronDown } from "lucide-react";
import { ConnectTabs } from "@/cad-fun/connect";
import { ConnectScript } from "@/cad-fun/connect-script";
import { siteGuide } from "@/cad-fun/site-guide";
import { HeroLogo } from "@/components/hero-logo";

/** The homepage's hero, the whole first screen under the header, and one thing: the TEXTTOCAD wordmark, small, one
 * muted line saying what text-to-cad is, the agent apps as a row of tabs on a hairline, and the chosen app's one
 * action (`ConnectTabs`, from the one guide: a chat app's connector, a coding agent's plugin, or the one-line install
 * for any agent). The block is the page's Install, at `#install`, and the header's Get started, at `#connect`.
 * Nothing else is on the screen but a mark at its foot that the page goes on. */
export function HeroSection() {
  const { guide } = siteGuide();
  return (
    // The screen's height less the header's (h-14): the small viewport height, which a phone's bars never cover.
    <section className="relative isolate flex min-h-[calc(100svh-3.5rem)] flex-col items-center px-4 sm:px-6">
      <h1 className="sr-only">text-to-cad: Design physical products with AI.</h1>
      {/* Anchored by its top, so nothing moves as the tab changes: a share of the screen's spare height above it,
          which leaves the wordmark, the line, the tabs and a button a little above the screen's middle. */}
      <div className="flex w-full flex-1 flex-col items-center pt-[clamp(2.5rem,calc((100svh_-_3.5rem_-_21rem)*0.42),14rem)] text-center">
        <HeroLogo />
        <p className="mt-5 text-[15px] leading-6 text-muted-foreground">Design physical products with AI</p>
        {/* `#install`: the stable address of the install, which older links name. */}
        <div id="install" className="mt-8 flex w-full scroll-mt-24 justify-center">
          <ConnectTabs guide={guide} />
        </div>
      </div>
      <a
        href="#features"
        aria-label="Features"
        className="mb-5 flex size-9 items-center justify-center rounded-full text-muted-foreground/70 transition-colors hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
      >
        <ChevronDown className="size-4" aria-hidden="true" />
      </a>
      <ConnectScript />
    </section>
  );
}
