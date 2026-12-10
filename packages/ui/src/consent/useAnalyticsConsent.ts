import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { AppSetting } from "../file-viewer/types.js";
import { translator } from "../i18n/core.js";

/** What a CAD app's server says about the usage stats text-to-cad sends (its telemetry). */
export interface AnalyticsConsent {
  /** Whether usage stats are shared: the settings' `telemetry.share`, the key a change names too. */
  share: boolean;
  /** Why: `environment` (DO_NOT_TRACK or CAD_TELEMETRY decided, and no click changes it), `choice`,
   * `default` (releases before opt-in only), `untold` (no answer yet: nothing sent), `unavailable`. */
  reason?: "environment" | "choice" | "default" | "untold" | "unavailable";
  /** Whether to put the question to the person (`ConsentCard`): nobody has answered, and the server may ask here --
   * never in CI or from a development install, the same gate as the first `cad` command's line. */
  ask?: boolean;
  /** The privacy policy. */
  policy: string;
}

/**
 * Settings' Telemetry switch, from the host's server (`consent()` reads, `consent(share)`
 * answers): read once, read again whenever the person comes back to the page (another view, the agent or
 * the CLI may have changed it meanwhile), and changed by a click. Telemetry is opt-in: it is off until the
 * person turns it on. Where the server says to ask (`ask`: nobody has answered, and not in CI or a development
 * install), `ask` is the question to put to them (`ConsentCard`),
 * with the privacy policy: `answer` keeps their yes or no, and either one ends the question for every CAD view.
 * A choice the environment made, or one already kept, asks nothing. Each read and answer takes a number and only the latest
 * one's reply is kept, so a read sent just before a click (the click's own focus) can never undo it. An
 * answer that did not arrive is read back rather than shown as kept. A choice the environment made shows
 * as fixed. Its label is in `locale`, the language the host hands the view (`environment.locale`).
 */
export function useAnalyticsConsent(consent: (share?: boolean) => Promise<AnalyticsConsent>, locale?: string) {
  const t = translator(locale);
  const [state, setState] = useState<AnalyticsConsent | null>(null);
  const turn = useRef(0);
  const read = useCallback(function read(share?: boolean) {
    const mine = ++turn.current;
    void consent(share).then(
      next => { if (mine === turn.current) setState(next); },
      () => { if (share !== undefined && mine === turn.current) read(); });
  }, [consent]);
  useEffect(() => { read(); }, [read]);
  useEffect(() => {
    const recheck = () => read();
    window.addEventListener("focus", recheck);
    return () => window.removeEventListener("focus", recheck);
  }, [read]);
  // Asked no more on this page once answered here (the reply's `choice` follows).
  const [settled, setSettled] = useState(false);
  const answer = useCallback((share: boolean) => {
    setSettled(true);
    setState(previous => previous && { ...previous, share });
    read(share);
  }, [read]);
  const ask = useMemo(() => ({
    open: state?.ask === true && !settled,
    policy: state?.policy,
    answer,
  }), [state, settled, answer]);
  const appSettings = useMemo<AppSetting[] | undefined>(() => state ? [{
    id: "analytics", checked: state.share, onCheckedChange: (checked: boolean) => answer(checked), info: t("consent.telemetryInfo"),
    ...(state.reason === "environment"
      ? { label: t("consent.shareUsageEnvironment"), disabled: true }
      : { label: t("consent.shareUsage") }),
  }] : undefined, [state, answer, t]);
  return { consent: state, appSettings, ask };
}
