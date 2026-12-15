import { TooltipHint } from "../../primitives/tooltip.jsx";
import { useI18n } from "../../i18n/index.js";

/**
 * The page's mark that it no longer hears its backend: "Not live", in the navbar's muted words, among the host's own
 * at the row's right ([The navbar](../../../docs/viewer-ux.md#the-navbar)), so it stands in the same place over a file
 * and over the home and never over the model. No icon, no colour and no button: nothing is broken on screen, and
 * there is nothing to press (the page reconnects by itself, and an action that needs the backend says so where it is
 * tried). Its hint says what it means.
 */
export function NotLiveMark() {
  const { t } = useI18n();
  return <TooltipHint content={t("live.notHint")}>
    <span role="status" tabIndex={0} data-not-live=""
      className="flex h-control shrink-0 cursor-default items-center rounded-md px-[calc(var(--cad-pad)-4px)] text-muted-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring/45">
      {t("live.not")}
    </span>
  </TooltipHint>;
}
