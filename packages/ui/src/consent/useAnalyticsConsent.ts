import { useMemo } from "react";
import type { AppSetting } from "../file-viewer/types.js";
import { translator } from "../i18n/core.js";

/** What a CAD app's server says about the usage stats text-to-cad sends (its telemetry). */
export interface AnalyticsConsent {
  /** Whether usage stats are shared: the settings' `telemetry.share`, the key a change names too. */
  share: boolean;
  /** Why: `environment` (DO_NOT_TRACK or CAD_TELEMETRY decided, and no click changes it), `choice`,
   * `default` (on by default: the person was told), `untold` (nothing sent yet), `unavailable`. */
  reason?: "environment" | "choice" | "default" | "untold" | "unavailable";
  /** The privacy policy. */
  policy: string;
}

/**
 * The app menu's Telemetry toggle, from the person's settings as the host holds them (`consent`: null before they are
 * read, or where the host keeps no usage stats), changed by a click through the host (`answer`), which shows the
 * answer at once. Nothing asks: text-to-cad's telemetry is on by default once a `cad` command has said so. A choice the
 * environment made shows as fixed. Its label is in `locale`, the language the host hands the view
 * (`environment.locale`).
 */
export function useAnalyticsConsent(consent: AnalyticsConsent | null, answer: (share: boolean) => void, locale?: string) {
  const t = translator(locale);
  const appSettings = useMemo<AppSetting[] | undefined>(() => consent ? [{
    id: "analytics", checked: consent.share, onCheckedChange: (checked: boolean) => answer(checked), info: t("consent.telemetryInfo"),
    ...(consent.reason === "environment"
      ? { label: t("consent.shareUsageEnvironment"), disabled: true }
      : { label: t("consent.shareUsage") }),
  }] : undefined, [consent, answer, t]);
  return { consent, appSettings };
}
