import { X } from "lucide-react";
import { useId, type MouseEvent } from "react";
import { Button } from "../primitives/button.jsx";
import { PANEL_PEEK_ELEVATION_CLASS } from "../file-viewer/panelPeek.js";
import { useI18n } from "../i18n/index.js";

/**
 * The telemetry question, asked of everyone until they answer (`useAnalyticsConsent`'s `ask`, while the server says
 * to: nobody has answered, and not in CI or a development install): one yes or no for usage counts, crash reports and the installer's failure report. Allow is the yes; No
 * thanks and the X are both a no, and either answer ends the question for every CAD view. Settings' Telemetry switch
 * changes it later. It is a card, not a dialog: nothing waits on it. `CadViewer` draws it, top-right under the navbar,
 * over every layer of the view (the design system's Layering). The privacy policy is a link to a new tab, or the
 * host's way of opening one (`follow`).
 */
export function ConsentCard({ policy, onAnswer, follow }: {
  policy?: string;
  onAnswer(share: boolean): void;
  follow?: (event: MouseEvent<HTMLAnchorElement>) => void;
}) {
  const { t } = useI18n();
  const id = useId();
  // The body says where the policy's link stands (`{policy}`), so each language places it in its own sentence.
  const [before, after = ""] = t("consent.card.body").split("{policy}");
  const link = policy
    ? <a href={policy} target="_blank" rel="noreferrer" onClick={follow} className="text-foreground underline underline-offset-2">{t("consent.card.policy")}</a>
    : t("consent.card.policy");
  return <div role="dialog" aria-modal="false" aria-labelledby={`${id}-title`} aria-describedby={`${id}-text`} data-consent="ask" data-panel-surface="card"
    className={`pointer-events-auto flex flex-col gap-2 rounded-[10px] border border-border bg-sidebar p-3 text-ui text-foreground ${PANEL_PEEK_ELEVATION_CLASS}`}>
    <div className="flex items-center justify-between gap-2">
      <h2 id={`${id}-title`} className="min-w-0 font-medium">{t("consent.card.title")}</h2>
      {/* Closing is an answer, No thanks: the card never comes back to ask again. */}
      <Button type="button" variant="ghost" size="icon-xs" aria-label={t("consent.card.close")} data-consent-close=""
        className="-my-1 -mr-1 text-muted-foreground hover:bg-accent hover:text-foreground" onClick={() => onAnswer(false)}>
        <X aria-hidden="true" />
      </Button>
    </div>
    <p id={`${id}-text`} className="text-muted-foreground">{before}{link}{after}</p>
    <div className="flex justify-end gap-2">
      <Button type="button" variant="outline" size="sm" onClick={() => onAnswer(false)}>{t("consent.card.no")}</Button>
      <Button type="button" size="sm" onClick={() => onAnswer(true)}>{t("consent.card.yes")}</Button>
    </div>
  </div>;
}
