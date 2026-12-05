import { Star } from "lucide-react";
import type { ReactNode } from "react";
import { AgentCarousel } from "@/components/agent-carousel";
import { DiscordLogo, GitHubLogo } from "@/components/brand-marks";
import { HeroGear } from "@/components/hero-gear";
import { InstallBox } from "@/components/install-box";
import { LogoBuild } from "@/components/logo-build";
import { Button } from "@/components/ui/button";
import {
  formatGitHubStars,
  getGitHubStars,
  GITHUB_REPO_URL,
  normalizeDiscordUrl,
} from "@/lib/github";
import { cn } from "@/lib/utils";

/** The homepage's hero, the whole first screen under the header: the TEXTTOCAD wordmark and the
 * tagline, the two calls to action (GitHub with its stars, Join Discord) and the one-line install
 * -- the page's Install, at `#install` -- centred, with the planetary gear turning in the
 * bottom-right corner behind them, then the agents it works with at the foot of the screen.
 * `Hero` is the same screen with its parts given: what another site shows in it (cad.fun's, built
 * from `src/cad-fun/`) differs only there. */
export async function HeroSection() {
  const stars = await getGitHubStars();
  return <Hero stars={stars} />;
}

/** What differs between the sites that show the hero; each part left out is the homepage's own. */
export type HeroProps = {
  /** The repository's star count beside GitHub, or none. */
  stars?: number | null;
  /** The page's heading, read by assistive technology alone (the wordmark says it on screen). */
  title?: string;
  /** The wordmark, over the tagline. */
  wordmark?: ReactNode;
  tagline?: ReactNode;
  /** The calls to action under the tagline. */
  actions?: ReactNode;
  /** What sits under them, at `#install`: the homepage's one-line install. Null for none. */
  install?: ReactNode | null;
  /** The turning gear behind the text, which needs the page's scripts. */
  gear?: boolean;
  /** Whether the hero fills the screen under the header, the agents at its foot; else it is as tall as what it
   * holds, the agents under the actions. */
  screen?: boolean;
};

export function Hero({
  stars = null,
  title = "text-to-cad: Design physical products with AI.",
  wordmark,
  tagline,
  actions,
  install,
  gear = true,
  screen = true,
}: HeroProps) {
  return (
    // The screen's height less the header's (h-14), so the agents sit above the fold on a phone
    // too: the small viewport height, which the browser's bars never cover.
    <section className={cn("flex flex-col", screen ? "min-h-[calc(100svh-3.5rem)]" : "pb-4")}>
      {/* The gear sits behind this part only, and fades out above the agents. */}
      <div className="relative isolate flex flex-1 flex-col">
        {gear ? <HeroGear /> : null}
        {/* Anchored high, under a gap that grows with the screen's height past 600px (by a fifth of
            each pixel more, by 0.15 on a phone, at most 8rem), so a tall screen's spare height
            gathers between the install box and the agents, where the gear's corner turns. Its gaps
            shrink on a short screen, and the wordmark with them, so the agents still fit above the
            fold on a laptop's 600-odd pixels under the browser's bars. */}
        <div className="mx-auto flex w-full max-w-[1200px] flex-col items-center px-4 pt-[clamp(1rem,calc((100svh_-_600px)*0.15_+_1rem),6rem)] pb-[clamp(0.75rem,2.5svh,2rem)] text-center sm:px-6 sm:pt-[clamp(1rem,calc((100svh_-_600px)*0.2_+_1rem),8rem)]">
          <h1 className="sr-only">{title}</h1>
          {/* A block of its own, so the centred column does not shrink the wordmark to fit. The gear's
              ring keeps clear of it and of the tagline (`data-gear-clear`). */}
          <div data-gear-clear className="w-full max-w-[min(800px,calc((100svh-3.5rem)*1.15))]">
            {wordmark ?? (
              <LogoBuild
                id="hero-wordmark"
                name="logo-texttocad"
                alt=""
                width={800}
                height={137}
                priority
                className="mx-auto h-auto w-full max-w-[800px]"
              />
            )}
          </div>
          <p data-gear-clear className="mt-[clamp(0.75rem,2.7svh,1.5rem)] text-2xl font-semibold tracking-tight text-foreground sm:text-3xl [@media(min-width:64rem)_and_(min-height:44rem)]:text-4xl">
            {tagline ?? (
              <>
                Design physical products with AI.{" "}
                <span className="text-brand-text">100% open source and free.</span>
              </>
            )}
          </p>

          <div className="mt-[clamp(1rem,3.6svh,2rem)] flex flex-wrap items-center justify-center gap-3">
            {actions ?? (
              <>
                <Button asChild size="lg" variant="outline" className="px-4">
                  <a
                    href={GITHUB_REPO_URL}
                    target="_blank"
                    rel="noreferrer"
                    aria-label={
                      stars === null
                        ? "text-to-cad on GitHub"
                        : `text-to-cad on GitHub, ${formatGitHubStars(stars)} stars`
                    }
                  >
                    <GitHubLogo />
                    GitHub
                    {stars !== null ? (
                      <>
                        <span className="mx-0.5 h-4 w-px bg-border" aria-hidden="true" />
                        <Star className="fill-current" aria-hidden="true" />
                        <span className="tabular-nums">{formatGitHubStars(stars)}</span>
                      </>
                    ) : null}
                  </a>
                </Button>
                <Button asChild size="lg" variant="outline" className="px-4">
                  <a href={normalizeDiscordUrl()} target="_blank" rel="noreferrer">
                    <DiscordLogo />
                    Join Discord
                  </a>
                </Button>
              </>
            )}
          </div>

          {install === null ? null : (
            // The stable address of the install (`/install` redirects here).
            <div id="install" className="mt-[clamp(0.75rem,2.7svh,1.5rem)] flex w-full max-w-[660px] scroll-mt-20 justify-center">
              {install ?? <InstallBox />}
            </div>
          )}
        </div>
      </div>

      {/* At the foot of the screen, a label over the agents' logos, no section title. Under the
          names, as much room as the label has over the glyphs (its 12px gap and the third of a tile
          above each glyph), so the strip closes the screen evenly: 36px under the 72px tiles, 40px
          under the 88px ones. */}
      <div id="agents" className="mx-auto w-full max-w-[1200px] scroll-mt-20 px-4 pb-9 sm:px-6 [@media(min-width:64rem)_and_(min-height:44rem)]:pb-10">
        <p className="text-center text-xs font-medium uppercase tracking-[0.14em] text-muted-foreground">
          WORKS WITH THESE AGENTS
        </p>
        <div className="mt-3">
          <AgentCarousel />
        </div>
      </div>
    </section>
  );
}
