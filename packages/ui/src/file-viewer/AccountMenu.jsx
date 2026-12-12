import { useState } from "react";
import { useI18n } from "@cad/ui/i18n";
import { useViewerMobile } from "./responsive.js";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@cad/ui/primitives/dropdown-menu";

// The account in the navbar (`navigation/ViewerNavbar.jsx`), just before the Settings cog, where the host's pages are a
// service's that people sign in to (`ViewerHost.account`, `host/types.ts`'s `AccountPort`): the same on the home and over
// a document. It is the person's, as Settings is, so it stands beside it.

/**
 * Its tile: the Settings cog's (`navigation/SettingsButton.jsx`), the control square, muted at rest, the accent fill
 * while its menu is open, so the two read as one pair.
 */
const ACCOUNT_TILE_CLASS = "grid size-control shrink-0 cursor-pointer place-items-center rounded-md text-muted-foreground outline-none transition-colors hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/45 data-[state=open]:bg-accent data-[state=open]:text-foreground";

/**
 * A measure of use as a person reads it, in their language: machine time in minutes under an hour, else in hours; what
 * is kept in the largest unit under which it is at least one (kB, MB, GB, each of 1024 of the next, as the service's
 * limits are set), each to one decimal at most; under a kilobyte, in bytes, the unit's whole word (its short form is
 * "byte" in English, whatever the count).
 * @param {"time" | "storage"} id
 * @param {number} value
 * @param {string} locale
 */
export function usageAmount(id, value, locale) {
  const amount = Math.max(0, Number(value) || 0);
  const number = (unit, scaled) => new Intl.NumberFormat(locale, { style: "unit", unit, unitDisplay: unit === "byte" ? "long" : "short",
    maximumFractionDigits: 1 }).format(scaled);
  if (id === "time") return amount < 3600 ? number("minute", Math.round(amount / 60)) : number("hour", amount / 3600);
  const units = [["gigabyte", 1024 ** 3], ["megabyte", 1024 ** 2], ["kilobyte", 1024]];
  const [unit, size] = units.find(([, each]) => amount >= each) ?? ["byte", 1];
  return number(unit, amount / size);
}

/**
 * The account's tile and its menu: a round mark of the account's first letter, in a control-sized tile, whose hint
 * (below it, none on a phone) and name say whose it is. Its menu, under the tile at the row's end: who is signed in (the name, then
 * the username, then the email, each where the host gives it), what the account used this month against what its plan allows (each a line and a thin bar), then the
 * account's own page (`manage`, a link) and Sign out, which signs out as the host does; a failure to sign out is said in
 * the menu, which stays open.
 *
 * @param {{ account: import("../host/types.js").AccountPort, tile?: string }} props
 */
export function AccountMenu({ account, tile = ACCOUNT_TILE_CLASS }) {
  const { t, locale } = useI18n();
  const mobile = useViewerMobile();
  const [failed, setFailed] = useState("");
  const [open, setOpen] = useState(false);
  const label = account.name || (account.username ? `@${account.username}` : "") || account.email;
  const initial = (label.trim()[0] ?? "?").toLocaleUpperCase(locale);
  const usage = account.usage ?? [];
  const signOut = event => {
    event.preventDefault();
    setFailed("");
    void Promise.resolve().then(() => account.signOut()).catch(error => setFailed(error instanceof Error ? error.message : String(error)));
  };
  return <DropdownMenu modal={false} open={open} onOpenChange={next => { setOpen(next); if (!next) setFailed(""); }}>
    <DropdownMenuTrigger asChild>
      <TooltipHint content={mobile ? null : label} side="bottom">
        <button type="button" aria-label={t("account.aria", { name: label })} className={tile} data-app-account="">
          <span className="grid size-5 place-items-center rounded-full bg-brand-subtle text-tiny leading-none font-medium text-foreground" aria-hidden="true">{initial}</span>
        </button>
      </TooltipHint>
    </DropdownMenuTrigger>
    <DropdownMenuContent side="bottom" align="end" sideOffset={6} collisionPadding={8} className="w-64" data-app-account-menu="">
      <div className="flex min-w-0 flex-col px-pad py-1.5" data-account-who="">
        {account.name ? <span className="truncate font-medium text-foreground">{account.name}</span> : null}
        {account.username ? <span className={account.name ? "truncate text-muted-foreground" : "truncate font-medium text-foreground"} data-account-username="">@{account.username}</span> : null}
        <span className="truncate text-muted-foreground">{account.email}</span>
      </div>
      {usage.length ? <>
        <DropdownMenuSeparator />
        <div className="grid gap-2 px-pad py-1.5" aria-label={t("account.usage")} role="group" data-account-usage="">
          <span className="text-xs text-muted-foreground">{t("account.usage")}</span>
          {usage.map(({ id, used, limit }) => {
            const share = limit > 0 ? Math.min(1, used / limit) : 0;
            const said = t("account.usageOf", { used: usageAmount(id, used, locale), limit: usageAmount(id, limit, locale) });
            return <div key={id} className="grid gap-1" data-account-usage-row={id}>
              <div className="flex min-w-0 items-baseline justify-between gap-2">
                <span className="truncate text-foreground">{t(`account.usage.${id}`)}</span>
                <span className="flex-none text-muted-foreground tabular-nums">{said}</span>
              </div>
              <div className="h-1 overflow-hidden rounded-full bg-muted" role="meter" aria-label={t(`account.usage.${id}`)} aria-valuemin={0}
                aria-valuemax={limit} aria-valuenow={Math.min(used, limit)} aria-valuetext={said}>
                <div className={share >= 0.9 ? "h-full bg-destructive" : "h-full bg-brand"} style={{ width: `${Math.round(share * 100)}%` }} />
              </div>
            </div>;
          })}
        </div>
      </> : null}
      <DropdownMenuSeparator />
      {account.manage ? <DropdownMenuItem asChild><a href={account.manage} className="no-underline" data-account-manage="">{t("account.manage")}</a></DropdownMenuItem> : null}
      <DropdownMenuItem onSelect={signOut} data-account-signout="">{t("account.signOut")}</DropdownMenuItem>
      {failed ? <p className="m-0 px-pad py-1.5 text-destructive" role="alert" data-account-failed="">{t("account.signOutFailed", { error: failed })}</p> : null}
    </DropdownMenuContent>
  </DropdownMenu>;
}
