import { useCallback, useState } from "react";
import { whatsNewEntry } from "./notes.js";

/** What a CAD app's server keeps of What's new (`/api/settings`' `whats_new`). */
export interface WhatsNewSettings {
  /** The releases, by their minor (`0.11`), whose notes the person has seen. */
  seen: string[];
  /** The release the engine runs, by its minor. */
  release: string | null;
}

/**
 * What's new, from the person's settings as the host holds them (`settings`: null before they are read, or where the
 * host keeps none): the release whose notes this view shows (`entry`, null for none: a new person, a release with no
 * notes or notes seen) and `dismiss`, which closes it at once and keeps it seen through the host (`see`, the releases
 * seen with this one added), for every view of the person's. Notes another view dismissed close here as the host's
 * settings say so.
 */
export function useWhatsNew(settings: WhatsNewSettings | null, see: (seen: readonly string[]) => void) {
  const [dismissed, setDismissed] = useState<string | null>(null);
  const found = settings ? whatsNewEntry(settings.release, settings.seen) : null;
  const entry = found && found !== dismissed ? found : null;
  const dismiss = useCallback(() => {
    if (!entry) return;
    setDismissed(entry);
    see([...(settings?.seen ?? []), entry]);
  }, [entry, settings, see]);
  return { entry, dismiss };
}
