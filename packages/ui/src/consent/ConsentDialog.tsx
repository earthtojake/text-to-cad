import { Button } from "../primitives/button.jsx";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../primitives/dialog.jsx";
import { useI18n } from "../i18n/index.js";

/**
 * The telemetry question, asked once where nobody has answered yet (`useAnalyticsConsent`'s `ask`): what is
 * shared and what never is, where to change it later, and two buttons, Share and No thanks, each kept as the
 * person's answer for every CAD view, as the app menu's switch keeps it. Escape or a press outside answers
 * nothing (`onLater`): telemetry stays off, and the next view asks again.
 */
export function ConsentDialog({ open, onAnswer, onLater }: {
  open: boolean; onAnswer(share: boolean): void; onLater(): void;
}) {
  const { t } = useI18n();
  return <Dialog open={open} onOpenChange={next => { if (!next) onLater(); }}>
    {open ? <DialogContent data-consent="ask">
      <DialogHeader>
        <DialogTitle>{t("consent.ask.title")}</DialogTitle>
      </DialogHeader>
      <DialogDescription className="flex flex-col gap-2 leading-5">
        <span>{t("consent.telemetryInfo")}</span>
        <span>{t("consent.ask.later")}</span>
      </DialogDescription>
      <DialogFooter>
        <Button size="sm" variant="outline" onClick={() => onAnswer(false)}>{t("consent.ask.no")}</Button>
        <Button size="sm" onClick={() => onAnswer(true)}>{t("consent.ask.yes")}</Button>
      </DialogFooter>
    </DialogContent> : null}
  </Dialog>;
}
