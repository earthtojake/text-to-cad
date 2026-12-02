import { useCallback, useMemo } from "react";

import { normalizeLocale, resolveLocale } from "./core.js";

/**
 * The app menu's Language row: the language in force, the one the context infers (what
 * Automatic means), the person's choice (null for Automatic) and how they change it.
 */
export interface LanguageSetting {
  locale: string;
  inferred: string;
  choice: string | null;
  onChoiceChange: (choice: string | null) => void;
}

/**
 * The person's language. By default it is inferred from the context the view runs in —
 * `preferred`, best first: the browser's languages, or the host's locale before them — as the
 * first one this viewer speaks, else English. A language chosen in the app menu overrides that,
 * and Automatic clears the override; the choice is the host's to keep (`choice`: what it holds, undefined
 * before it has read it; `choose(locale | null)`: the person's, kept and shown at once — `settings.json` in
 * text-to-cad's state directory, one choice for every CAD view of the person's, or a browser's own storage).
 * `initial` is a choice the host already read, so the first paint is in it.
 */
export function useLanguage(choice: string | null | undefined, choose: (locale: string | null) => void,
  { preferred = [], initial = null }: { preferred?: readonly (string | undefined)[]; initial?: string | null } = {}) {
  const chosen = choice === undefined ? normalizeLocale(initial) ?? null : normalizeLocale(choice) ?? null;
  const key = preferred.join("\n");
  const inferred = useMemo(() => resolveLocale(key.split("\n")), [key]);
  const locale = chosen ?? inferred;
  const change = useCallback((next: string | null) => {
    const wanted = next === null ? null : normalizeLocale(next);
    if (wanted === undefined) return;
    choose(wanted);
  }, [choose]);
  const setting = useMemo<LanguageSetting>(() => ({ locale, inferred, choice: chosen, onChoiceChange: change }), [locale, inferred, chosen, change]);
  return { locale, language: setting };
}
