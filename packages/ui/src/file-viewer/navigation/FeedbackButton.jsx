import { MessageSquareExclamationPoint } from "lucide-react";
import { useContext, useRef, useState } from "react";

import { useI18n } from "@cad/ui/i18n";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { cn } from "@cad/ui/utils";

import { FeedbackDialog } from "../../feedback/FeedbackDialog.js";
import { ViewerElementContext, ViewerHostContext } from "../../host/context.js";
import { useViewerMobile } from "../responsive.js";
import { useControlUsage } from "../../usage/controls.js";

// The navbar's control tall and `rounded-md`, as Donate is, with Donate's padding, type and glyph, but neutral: an
// edge and the page's fill, the accent under the pointer and while its dialog is open. On a phone, the control
// square with the glyph alone.
const FEEDBACK_CLASS = "flex h-control shrink-0 items-center justify-center gap-1.5 rounded-md border border-border bg-background text-xs font-medium "
  + "text-foreground outline-none transition-colors hover:bg-accent aria-expanded:bg-accent focus-visible:ring-2 focus-visible:ring-ring/45 "
  + "dark:bg-input/30 dark:hover:bg-accent [&_svg]:size-glyph-sm [&_svg]:shrink-0 [&_svg]:text-muted-foreground";

/**
 * The navbar's Feedback, before Settings, over every file and the home alike, where the host sends reports
 * (`ViewerHost.feedback`): a button with a speech bubble and "Feedback" (on a phone the bubble alone, named
 * "Feedback"), its hint "Report a bug or suggest an idea". It opens the feedback dialog (`FeedbackDialog`), on Bug
 * where an error's card is on the page, else on the person's own choice; a press is counted as Settings' Send
 * feedback is (`feedback`). Settings' About keeps its Send feedback too.
 */
export function FeedbackButton() {
  const { t } = useI18n();
  const mobile = useViewerMobile();
  const usage = useControlUsage();
  const host = useContext(ViewerHostContext);
  const viewer = useContext(ViewerElementContext);
  const button = useRef(null);
  const [open, setOpen] = useState(false);
  const [request, setRequest] = useState(undefined);
  if (!host?.feedback) return null;
  const label = t("navbar.feedback");
  const press = () => {
    const root = viewer?.current ?? button.current?.closest(".text-to-cad-file-viewer") ?? button.current?.ownerDocument;
    const error = root?.querySelector?.('[data-viewer-alert-card][data-alert-severity="error"]');
    usage.used("feedback");
    setRequest(error ? { kind: "bug" } : undefined);
    setOpen(true);
  };
  return <>
    <TooltipHint content={mobile ? null : t("navbar.feedbackHint")} side="bottom">
      <button ref={button} type="button" aria-label={mobile ? label : undefined} aria-haspopup="dialog" aria-expanded={open} onClick={press}
        className={cn(FEEDBACK_CLASS, mobile ? "w-control" : "px-pad")} data-navbar-feedback="">
        <MessageSquareExclamationPoint aria-hidden="true" />{mobile ? null : label}
      </button>
    </TooltipHint>
    <FeedbackDialog open={open} onOpenChange={setOpen} request={request} />
  </>;
}
