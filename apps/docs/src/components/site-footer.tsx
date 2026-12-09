import { GITHUB_REPO_URL, normalizeDiscordUrl } from "@/lib/github";

const LINK = "transition hover:text-foreground";

// The site's one footer, a quiet line: the service's and the site's Terms and Privacy and its rules (the service's
// own pages), the notice for the software a person installs, the project, then who made it; wrapping on a phone.
// `wide`: as wide as the documentation's columns.
export function SiteFooter({ wide = false }: { wide?: boolean }) {
  return (
    <footer className="border-t border-border py-6">
      <div className={`mx-auto flex w-full flex-wrap justify-end gap-x-5 gap-y-2 px-4 text-xs text-muted-foreground sm:px-6 ${wide ? "max-w-[1400px]" : "max-w-[1200px]"}`}>
        <a className={LINK} href="/terms">Terms</a>
        <a className={LINK} href="/privacy">Privacy</a>
        <a className={LINK} href="/acceptable-use">Acceptable use</a>
        <a className={LINK} href="/privacy-policy">Software privacy notice</a>
        <a className={LINK} href={GITHUB_REPO_URL} target="_blank" rel="noreferrer">GitHub</a>
        <a className={LINK} href={normalizeDiscordUrl()} target="_blank" rel="noreferrer">Discord</a>
        <a className={LINK} href="https://x.com/earthtojake" target="_blank" rel="noreferrer">
          Made by @earthtojake
        </a>
      </div>
    </footer>
  );
}
