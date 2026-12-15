"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { GitHubLogo } from "@/components/brand-marks";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatGitHubStars, GITHUB_REPO_URL } from "@/lib/github";
import { cn } from "@/lib/utils";

// A tab of the header, Shop or Docs: marked while a page under it is open.
function NavLink({ href, children }: { href: string; children: string }) {
  const current = usePathname().startsWith(href);
  return (
    <Link
      href={href}
      aria-current={current ? "page" : undefined}
      className={cn(
        "rounded-md px-2.5 py-1.5 text-sm font-medium transition hover:bg-accent hover:text-foreground",
        current ? "text-foreground" : "text-muted-foreground",
      )}
    >
      {children}
    </Link>
  );
}

// Where a visitor signs in, and where one signed in is sent, the account's home: the service's own pages, not this
// site's.
const SIGN_IN = "/signin?next=%2Fhome";
// The homepage's tabs, where a visitor connects their agent.
const GET_STARTED = "/#connect";

export function SiteHeaderClient({
  githubStars,
  wide = false,
  plain = false,
}: {
  githubStars: number | null;
  wide?: boolean;
  plain?: boolean;
}) {
  const githubLabel =
    githubStars === null
      ? "Open text-to-cad on GitHub"
      : `Open text-to-cad on GitHub, ${formatGitHubStars(githubStars)} stars`;

  return (
    <header className={cn("z-40 h-14 shrink-0 overflow-hidden", plain ? "bg-background" : "sticky top-0 border-b border-border bg-sidebar")}>
      <div className={cn("mx-auto flex h-full w-full items-center gap-3 px-4 sm:px-6", wide ? "max-w-[1400px]" : "max-w-[1200px]")}>
        {/* The C mark and the name, one link home, always there. */}
        <Link href="/" aria-label="text-to-cad home" className="flex shrink-0 items-center gap-2 rounded-md">
          <Image
            src="/brand/logo-c.svg"
            alt=""
            width={24}
            height={24}
            unoptimized
            priority
            className="h-6 w-auto shrink-0"
          />
          <span className="text-base font-semibold tracking-tight text-foreground sm:text-lg">text-to-cad</span>
        </Link>

        <div className="ml-auto flex shrink-0 items-center gap-1">
          <NavLink href="/shop">Shop</NavLink>
          <NavLink href="/docs">Docs</NavLink>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                asChild
                variant="ghost"
                className="px-2 text-muted-foreground hover:text-foreground"
              >
                <a
                  href={GITHUB_REPO_URL}
                  target="_blank"
                  rel="noreferrer"
                  aria-label={githubLabel}
                >
                  <GitHubLogo className="size-4" />
                  {githubStars !== null ? (
                    <span className="text-sm font-medium tabular-nums max-sm:hidden">
                      {formatGitHubStars(githubStars)}
                    </span>
                  ) : null}
                </a>
              </Button>
            </TooltipTrigger>
            <TooltipContent side="bottom">GitHub</TooltipContent>
          </Tooltip>
          {/* The account, the service's own pages: plain links, which the site's router has no part in. */}
          <a
            href={SIGN_IN}
            className="rounded-md px-2.5 py-1.5 text-sm font-medium text-muted-foreground transition hover:bg-accent hover:text-foreground"
          >
            Sign in
          </a>
          {/* The one link in the page's own colour: the header has no button. */}
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- `/` is the server's to answer: signed in, it is the account's home */}
          <a
            href={GET_STARTED}
            className="rounded-md px-2.5 py-1.5 text-sm font-medium text-foreground transition hover:bg-accent max-sm:hidden"
          >
            Get started
          </a>
        </div>
      </div>
    </header>
  );
}
