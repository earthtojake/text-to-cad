import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { Check, CircleAlert, Copy, X } from "lucide-react";
import { Button } from "@cad/ui/primitives/button";
import { ScrollArea } from "@cad/ui/primitives/scroll-area";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { cn } from "@cad/ui/utils";
import { english, useI18n } from "@cad/ui/i18n";
import { useViewerAlertSlot } from "../../../file-viewer/alertSlot.js";
import { useFollow } from "../../../file-viewer/navigation/NavbarLinks.jsx";
import { useViewerMobile } from "../../../file-viewer/responsive.js";
import { hasOpenPopup, ownsEscape } from "../../../lib/popups.js";
import { isEditableTarget } from "../viewport/dom.js";
import { ViewerHostContext } from "../../../host/context.js";
import { FeedbackDialog } from "../../../feedback/FeedbackDialog.js";
import { ViewCaptureContext } from "../../../feedback/screenshots.js";
import { alertReport } from "./bugReport.js";

/**
 * Whether the card can be put away. The viewport is the one place a file's problem is said, so
 * it shows every alert; one the model survives can be dismissed: a failed update of the model
 * (`blocking: false` — the previous version is still on screen), a host's own alert that blocks
 * nothing (a failed update of cad, `@cad/ui/update`) and a warning beside the model.
 */
export function alertDismissible(alert, hasContent) {
  return alert.blocking === false || (hasContent && alert.severity === "warning");
}

// The same failure raised again is the same alert, even as a new object.
const alertKey = alert => JSON.stringify([alert.severity, alert.title, alert.message, alert.reason, alert.details]);
/** What the card is headed, and what its icon in the navbar is called, in `t`'s language where the alert names none. */
const alertTitle = (alert, t = english) => alert.title || alert.summary || t("alert.undisplayable");
/** The card's icon colour: the warning's amber (`--warning`) for a warning, the destructive red for an error. */
const alertTone = alert => alert.severity === "warning" ? "text-warning" : "text-destructive";

// The card's own icon, in its colour, as the navbar draws a renderer's action (`FileViewer.tsx`
// hands an action's `icon` its size).
const NavbarErrorIcon = ({ className, ...props }) => <CircleAlert {...props} className={cn(className, "text-destructive")} />;
const NavbarWarningIcon = ({ className, ...props }) => <CircleAlert {...props} className={cn(className, "text-warning")} />;
const NO_ACTIONS = Object.freeze([]);

/**
 * A standing alert's icon, as the navbar draws it (a `FileNavigationAction`): the card's own icon, in its colour,
 * named after the alert, there for as long as the alert stands. The file's card publishes it as its renderer's action
 * (`useAlertDismissal`); a host's card, the file viewer draws after it (`CadViewer.tsx`'s `alert`).
 * @param {object} alert
 * @param {() => void} onInvoke  Puts the card away, or brings it back.
 * @param {(key: string, params?: Record<string, unknown>) => string} [t]
 */
export function alertNavigationAction(alert, onInvoke, t = english, id = "viewer-alert") {
  return { id, label: alertTitle(alert, t), icon: alert.severity === "warning" ? NavbarWarningIcon : NavbarErrorIcon, onInvoke };
}

/**
 * The card's dismissal, held by the frame that shows it (`RendererShell.jsx`, or a renderer that draws the card itself) so
 * that it outlives the card: which alert the person put away — only one the model survives
 * (`alertDismissible`) — for as long as that alert stands. Once it changes, or clears (a retry
 * that fails the same way is raised again), or another file opens (`scope`), the dismissal is
 * forgotten and the card shows. For as long as an alert stands, put away or not, the navbar has
 * its icon: the card's own, in its colour, named after the alert, leftmost of the navbar's right-hand
 * controls — the renderer's navbar action (`onNavigationActionsChange`), before the host's actions,
 * Settings and the view's controls. Pressing it toggles a card that can be put away (as its X does,
 * and back); a card that cannot stays. The icon goes with the alert, and with the view. Where
 * there is no navbar (preview, a view shown small) there is no icon either.
 *
 * @param {object | null} alert  The alert the card shows.
 * @param {{ hasContent?: boolean, scope?: string,
 *   onNavigationActionsChange?: ((actions: readonly import("../../../file-viewer/types.js").FileNavigationAction[]) => void) | null }} [options]
 * @returns {{ dismissed: boolean, dismiss(): void }}
 */
export function useAlertDismissal(alert, { hasContent = false, scope = "", onNavigationActionsChange = null } = {}) {
  const { t } = useI18n();
  const key = alert ? alertKey(alert) : "";
  const [put, setPut] = useState(null);
  // The dismissal of the alert on screen alone: when it is not that alert any more, it is gone.
  const stale = put !== null && (put.key !== key || put.scope !== scope);
  if (stale) setPut(null);
  const dismissible = alert ? alertDismissible(alert, hasContent) : false;
  const dismissed = !stale && put !== null && dismissible;
  const dismiss = useCallback(() => { if (key) setPut({ key, scope }); }, [key, scope]);
  const reopen = useCallback(() => setPut(null), []);
  // The navbar's icon: it puts a card that can be put away away, and brings it back; a card that cannot stays.
  const toggle = useCallback(() => {
    if (!dismissible) return;
    if (dismissed) reopen(); else dismiss();
  }, [dismissible, dismissed, reopen, dismiss]);
  const title = alert ? alertTitle(alert, t) : "";
  const warning = alert?.severity === "warning";
  const published = useRef(false);
  // The file viewer holds a host's card back while this one is on screen (`file-viewer/alertSlot.js`).
  const slot = useViewerAlertSlot();
  const standing = Boolean(alert);
  const onScreen = standing && !dismissed;
  useEffect(() => (onScreen && slot ? slot() : undefined), [onScreen, slot]);
  useEffect(() => {
    if (!onNavigationActionsChange) return;
    if (standing) {
      onNavigationActionsChange([alertNavigationAction({ severity: warning ? "warning" : "error", title }, toggle, t)]);
      published.current = true;
    } else if (published.current) {
      onNavigationActionsChange(NO_ACTIONS);
      published.current = false;
    }
  }, [standing, title, warning, toggle, onNavigationActionsChange, t]);
  // Gone with the view: nothing of it is left in the navbar.
  useEffect(() => () => { if (published.current) onNavigationActionsChange?.(NO_ACTIONS); }, [onNavigationActionsChange]);
  return { dismissed, dismiss };
}

/** How long a copy's tick shows: Quick Edit's. */
export const COPIED_MS = 1600;

/**
 * The card's Details: the whole diagnostic in a box that scrolls, with a copy icon in its
 * top-right corner, as a code block on GitHub has. It
 * copies all of the details, however far they scroll, through the host's clipboard
 * (`ClipboardPort.writeText`); a host with no clipboard gets no icon. A copy shows a tick for a
 * moment. A copy the clipboard refuses is said under the box, where the text stays to select.
 */
function AlertDetails({ details, clipboard }) {
  const { t } = useI18n();
  const [copy, setCopy] = useState("");
  const tick = useRef(0);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; clearTimeout(tick.current); };
  }, []);
  const canCopy = typeof clipboard?.writeText === "function";
  const write = () => {
    clearTimeout(tick.current);
    setCopy("");
    // The write starts inside the press: a browser lets a page write its clipboard only then.
    let written;
    try { written = Promise.resolve(clipboard.writeText(details)); } catch (error) { written = Promise.reject(error); }
    written.then(() => {
      if (!mounted.current) return;
      setCopy("copied");
      tick.current = setTimeout(() => setCopy(""), COPIED_MS);
    }, () => { if (mounted.current) setCopy("failed"); });
  };
  const copied = copy === "copied";
  return <>
    <div className="relative mt-1.5" data-alert-details="">
      <ScrollArea className="max-h-48 rounded-sm bg-muted">
        <pre className={cn("whitespace-pre-wrap break-words px-2 py-1.5 font-mono text-xs select-text", canCopy && "pr-8")}>{details}</pre>
      </ScrollArea>
      {canCopy ? (
        <TooltipHint content={copied ? t("alert.copied") : t("alert.copy")} side="bottom">
          <Button type="button" variant="ghost" size="icon-xs" aria-label={copied ? t("alert.detailsCopied") : t("alert.copyDetails")}
            className="absolute right-1 top-1 size-icon-button text-muted-foreground hover:bg-background hover:text-foreground"
            onClick={write} data-alert-details-copy="">
            {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          </Button>
        </TooltipHint>
      ) : null}
    </div>
    {copy === "failed" ? <p role="status" className="mt-1.5">{t("alert.copyFailed")}</p> : null}
  </>;
}

/**
 * The card over the viewport for the alert it shows. One the model survives can be put
 * away (`onDismiss`, while it stands: `useAlertDismissal`) — the previous version is there to
 * inspect and to pick from — and is brought back from its icon in the navbar. Long compiler
 * output stays complete in a scrollable diagnostic, never clipped, and its copy icon copies all
 * of it (`AlertDetails`). Retry reloads the file (an alert's `retryLabel` says it in words of its own,
 * where its retry is no reload: a failed update's "Try again"); where
 * the host sends reports (`ViewerHost.feedback`), Report bug beside it opens the feedback dialog on Bug with what the
 * card says attached (`alertReport`), about `file` (its path as the alert names it, absolute: the report names only
 * the file, and carries no path of this machine). An alert's `link` is a link beside them, followed as every link of the
 * viewer's is, and its `dismissLabel` a button in words that puts it away, in place of the X (a notice of the project's). `closeOnEscape`: Escape puts a card that can be put away
 * away too, before the view's own steps and after whatever spends it first (a popup, a field, a card of the view's
 * own): a host's card, which stands over every view.
 *
 * @param {{ alert: object | null, hasContent?: boolean, onReload?: (() => void) | null, file?: string,
 *   dismissed?: boolean, onDismiss?: (() => void) | null, closeOnEscape?: boolean }} props
 */
export default function ViewerAlertCard({ alert: shown, hasContent, onReload, file = "", dismissed = false, onDismiss = null, closeOnEscape = false }) {
  const mobile = useViewerMobile();
  const host = useContext(ViewerHostContext);
  const { t } = useI18n();
  const follow = useFollow(host?.links);
  const [reporting, setReporting] = useState(false);
  // A view to picture for the report only where the model is on screen under the card: a file that did not open has none.
  const capture = useContext(ViewCaptureContext);
  const dismissible = Boolean(shown) && !dismissed && Boolean(onDismiss) && alertDismissible(shown, hasContent);
  const escape = useRef(onDismiss);
  escape.current = onDismiss;
  useEffect(() => {
    if (!closeOnEscape || !dismissible) return undefined;
    // Before the view's own steps (the tool in hand, the selection: it is the innermost thing on screen), after a
    // popup, a field or a card that spends its own Escape.
    const onKeyDown = event => {
      if (event.key !== "Escape" || event.defaultPrevented || isEditableTarget(event.target) || ownsEscape(event.target)
        || hasOpenPopup(document.body)) return;
      event.preventDefault();
      escape.current?.();
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [closeOnEscape, dismissible]);
  if (!shown || dismissed) return null;
  const reason = String(shown.reason || "");
  const shortReason = reason.split("\n").find((line) => line.trim()) || "";
  const readableReason = shortReason.length > 360 ? `${shortReason.slice(0, 360)}…` : shortReason;
  const title = alertTitle(shown, t);
  // The report is the project's, in English where the alert names no title: the alert's own or English's. An error that
  // is the model's to correct (`reportable: false`, `buildFailedAlert`) is no bug of the project's.
  const report = shown.reportable !== false && host?.feedback ? alertReport({ ...shown, title: alertTitle(shown) }, { file }) : null;
  return (
    <div className={cn("pointer-events-none absolute inset-0 z-30 flex min-w-0 items-center justify-center py-3", mobile ? "px-3" : "px-4")}>
      <div
        role="alert"
        data-viewer-alert-card=""
        data-alert-severity={shown.severity}
        // The file the card is about, for a picture of the page to write it as its name (`feedback/pageShot.ts`).
        data-alert-file={file || undefined}
        className="bg-popover pointer-events-auto flex w-full max-w-md min-w-0 max-h-full flex-col overflow-hidden rounded-md border text-left text-ui text-popover-foreground shadow-md"
      >
        <ScrollArea className="min-h-0 flex-1" viewportClassName="p-3">
          <div className="mb-1.5 flex items-start gap-2">
            <h2 className="flex min-w-0 flex-1 items-start gap-1.5 font-medium text-foreground">
              <CircleAlert className={cn("mt-0.5 size-4 shrink-0", alertTone(shown))} aria-hidden="true" />
              {title}
            </h2>
            {dismissible && !shown.dismissLabel ? (
              <Button type="button" variant="ghost" size="icon-xs" className="-mr-1 -mt-0.5" aria-label={t("alert.dismiss")} onClick={onDismiss}>
                <X aria-hidden="true" />
              </Button>
            ) : null}
          </div>
          <div className="space-y-2 text-xs text-muted-foreground">
            {/* What the file looks like, where the view cannot draw it (its picture, the host's). */}
            {shown.picture ? <img src={shown.picture} alt="" className="max-h-48 w-full rounded-sm object-contain" data-alert-picture="" /> : null}
            {shown.message ? <p className="whitespace-pre-line break-words">{shown.message}</p> : null}
            {readableReason ? <p className="break-words text-foreground">{readableReason}</p> : null}
            {shown.recovery ? <p className="break-words">{shown.recovery}</p> : null}
            {shown.details ? (
              <details>
                <summary className="w-fit cursor-pointer rounded-sm text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">{t("alert.details")}</summary>
                {/* New details start afresh: a tick or a refusal belongs to the details it copied. */}
                <AlertDetails key={shown.details} details={shown.details} clipboard={host?.clipboard} />
              </details>
            ) : null}
            {shown.reload || report || shown.link || shown.action || (dismissible && shown.dismissLabel) ? (
              <div className="flex flex-wrap gap-2 pt-0.5">
                {shown.reload ? (
                  <Button type="button" variant="outline" size="xs" onClick={onReload} disabled={!onReload}>
                    {shown.retryLabel || t("alert.retry")}
                  </Button>
                ) : null}
                {report ? (
                  <Button type="button" variant="outline" size="xs" aria-haspopup="dialog" aria-expanded={reporting}
                    onClick={() => setReporting(true)} data-report-bug="">{t("alert.reportBug")}</Button>
                ) : null}
                {shown.action ? (
                  <Button type="button" variant="outline" size="xs" onClick={shown.action.onInvoke} data-alert-action="">{shown.action.label}</Button>
                ) : null}
                {shown.link ? (
                  <Button asChild variant="outline" size="xs">
                    <a href={shown.link.href} target="_blank" rel="noreferrer" onClick={follow} data-alert-link="">{shown.link.label}</a>
                  </Button>
                ) : null}
                {dismissible && shown.dismissLabel ? (
                  <Button type="button" variant="outline" size="xs" onClick={onDismiss}>{shown.dismissLabel}</Button>
                ) : null}
              </div>
            ) : null}
          </div>
        </ScrollArea>
      </div>
      {report ? <ViewCaptureContext.Provider value={hasContent ? capture : null}>
        <FeedbackDialog open={reporting} onOpenChange={setReporting} request={{ kind: "bug", alert: report }} />
      </ViewCaptureContext.Provider> : null}
    </div>
  );
}
