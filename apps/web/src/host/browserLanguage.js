/**
 * The person's language where the page has no server to keep it (a share's page): their choice in the
 * app menu, kept in this browser's localStorage, so it holds for every page of this viewer the browser opens,
 * as `settings.json` does for every CAD view where there is an engine. `read()` the choice (null: Automatic),
 * `write(locale)` keeps one, `write(null)` clears it; a storage that refuses keeps nothing and reads none.
 */
export const LANGUAGE_KEY = "text-to-cad:language";

/**
 * @param {Pick<Storage, "getItem" | "setItem" | "removeItem">} [storage]
 * @returns {{ read(): string | null, write(locale: string | null): void }}
 */
export function browserLanguage(storage = window.localStorage) {
  return {
    read() {
      try { return storage.getItem(LANGUAGE_KEY) || null; } catch { return null; }
    },
    write(locale) {
      try {
        if (locale === null) storage.removeItem(LANGUAGE_KEY);
        else storage.setItem(LANGUAGE_KEY, locale);
      } catch { /* kept nowhere: the page reads in what the context infers next time */ }
    },
  };
}
