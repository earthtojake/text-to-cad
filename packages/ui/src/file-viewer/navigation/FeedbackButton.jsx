import { MessageSquareExclamationPoint } from "lucide-react";
import { useContext, useRef, useState } from "react";

import { useI18n } from "@cad/ui/i18n";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { cn } from "@cad/ui/utils";

import { FeedbackDialog, useFeedbackShot } from "../../feedback/FeedbackDialog.js";
import { ViewerElementContext, ViewerHostContext } from "../../host/context.js";
import { useControlUsage } from "../../usage/controls.js";

// The navbar's control tall and `rounded-md`, as Donate is, with Donate's padding, type and glyph, but neutral: an
// edge and the page's fill, the accent under the pointer and while its dialog is open.
const FEEDBACK_CLASS = "flex h-control shrink-0 items-center justify-center gap-1.5 rounded-md border border-border bg-background text-xs font-medium "
  + "text-foreground outline-none transition-colors hover:bg-accent aria-expanded:bg-accent focus-visible:ring-2 focus-visible:ring-ring/45 "
  + "dark:bg-input/30 dark:hover:bg-accent [&_svg]:size-glyph-sm [&_svg]:shrink-0 [&_svg]:text-muted-foreground";

/**
 * What opens the feedback dialog from the navbar, its Feedback button or a phone's ⋯ menu's row: whether it is open,
 * where from (`request`), and `start`, which opens it on Bug where an error's card is on the page (looked for from
 * `from`, an element in the viewer), else on the person's own choice, with a picture of the page taken just before
 * (`useFeedbackShot`), and counts the press as Settings' Send feedback is (`feedback`). `sends`: whether the host takes reports at all (`ViewerHost.feedback`).
 */
export function useFeedbackOpener() {
  const usage = useControlUsage();
  const host = useContext(ViewerHostContext);
  const viewer = useContext(ViewerElementContext);
  const [open, setOpen] = useState(false);
  const [request, setRequest] = useState(undefined);
  const shoot = useFeedbackShot();
  const start = from => {
    const root = viewer?.current ?? from?.closest?.(".text-to-cad-file-viewer") ?? from?.ownerDocument ?? null;
    const error = root?.querySelector?.('[data-viewer-alert-card][data-alert-severity="error"]');
    usage.used("feedback");
    // The page's picture first, then the dialog over it.
    void shoot().then(shot => {
      setRequest({ ...(error ? { kind: "bug" } : null), shot });
      setOpen(true);
    });
  };
  return { sends: Boolean(host?.feedback), open, setOpen, request, start };
}

/**
 * The navbar's Feedback, before Settings, over every file and the home alike, on a desktop's row, where the host sends
 * reports (`ViewerHost.feedback`): a button with a speech bubble and "Feedback", its hint "Report a bug or suggest an
 * idea". It opens the feedback dialog (`FeedbackDialog`, `useFeedbackOpener`). A phone's row has it in its ⋯ menu
 * (`ViewerNavbar.jsx`). Settings' About keeps its Send feedback too.
 */
export function FeedbackButton() {
  const { t } = useI18n();
  const button = useRef(null);
  const feedback = useFeedbackOpener();
  if (!feedback.sends) return null;
  return <>
    <TooltipHint content={t("navbar.feedbackHint")} side="bottom">
      <button ref={button} type="button" aria-haspopup="dialog" aria-expanded={feedback.open} onClick={() => feedback.start(button.current)}
        className={cn(FEEDBACK_CLASS, "px-pad")} data-navbar-feedback="">
        <MessageSquareExclamationPoint aria-hidden="true" />{t("navbar.feedback")}
      </button>
    </TooltipHint>
    <FeedbackDialog open={feedback.open} onOpenChange={feedback.setOpen} request={feedback.request} />
  </>;
}
