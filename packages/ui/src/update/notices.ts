import type { ViewerAlert } from "../file-viewer/types.js";

// The project's notices (the engine's facts' `notices`: `cad/_update/notices.py`): words for every cad older than
// a release, each shown as the viewer's alert card until the person dismisses it, which the person's settings keep
// (`NoticeDismissals`: the person's settings', so one dismissal holds in every view of both apps).

/** One notice, as the server says it: its id, its words (English, plain text) and its link, where it has one. */
export interface Notice {
  id: string;
  text: string;
  url?: string;
}

// A link the card follows: only the project's own site or repository, over https, as the feed and the server allow.
const NOTICE_URL = /^https:\/\/(?:texttocad\.dev|github\.com\/earthtojake\/text-to-cad)(?:[/?#][\x21-\x7e]*)?$/;

/** The notices of a server's answer that the page can show, each with an id and words; anything else is left out. */
export function noticesOf(given: unknown): Notice[] {
  if (!Array.isArray(given)) return [];
  return given.flatMap((notice: unknown) => {
    const { id, text, url } = (notice ?? {}) as Record<string, unknown>;
    if (typeof id !== "string" || !id || typeof text !== "string" || !text) return [];
    return [{ id, text, ...(typeof url === "string" && NOTICE_URL.test(url) ? { url } : {}) }];
  });
}

/**
 * The notices the person dismissed, as the host holds them (the person's settings, `Workspace.settings`), and how one
 * is added: kept for every view of both apps.
 */
export interface NoticeDismissals {
  /** The ids the person dismissed: null until the host has read them (no notice is said before). */
  dismissed: readonly string[] | null;
  /** The person dismissed one. */
  dismiss(id: string): void;
}

/**
 * A notice as the viewer's alert card says it (`ViewerAlertCard`, through `CadViewer`'s `alert`): a warning that
 * blocks nothing, headed by the notice's own words, shown as text; "Learn more", its link, where it has one; and
 * Dismiss. No Report Issue: it is the project's own word.
 */
export function noticeAlert(notice: Notice, t: (key: string, params?: Record<string, unknown>) => string): ViewerAlert {
  return {
    severity: "warning", kind: "notice", blocking: false, reportable: false, title: notice.text,
    ...(notice.url ? { link: { label: t("alert.learnMore"), href: notice.url } } : {}),
    dismissLabel: t("alert.dismiss"),
  };
}
