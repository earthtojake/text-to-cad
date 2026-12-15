import type { HistoryPort, ViewStep } from '@cad/ui/host';
import { pageAddress, readDocumentId, readHomePlace } from '../client/workbench/fileParam.js';

/**
 * The web page's history: the browser's own. Where the view is, is the page's address (`fileParam.js`: a document's
 * page `/p/<id>`, the home at `home`, `/` but on an account's service, and its places in the query); a step the view goes to is a new entry of the browser's
 * history (or this one's, in its place), and the browser's Back and Forward move it, which the view hears
 * (`popstate`). Every step has an address of its own, for a link and for Open in new tab. The view draws no Back or
 * Forward of its own: the browser's are the page's.
 */
export function createAddressHistory(page: Window = window, { home = '/' }: { home?: string } = {}): HistoryPort {
  const read = (): ViewStep => ({ document: readDocumentId(page.location.pathname) || '', place: readHomePlace(page.location.search) });
  let address = '';
  let current: ViewStep = read();
  // The same step object until the address moves (a store's snapshot).
  const now = () => {
    const at = `${page.location.pathname}${page.location.search}`;
    if (at !== address) { address = at; current = read(); }
    return current;
  };
  const listeners = new Set<() => void>();
  const moved = () => { for (const listener of [...listeners]) listener(); };
  const hrefOf = (step: ViewStep) => pageAddress(step.document ? { id: step.document } : { place: step.place },
    { search: page.location.search, hash: page.location.hash, home });
  return {
    current: now,
    subscribe(listener) {
      if (!listeners.size) page.addEventListener('popstate', moved);
      listeners.add(listener);
      return () => { listeners.delete(listener); if (!listeners.size) page.removeEventListener('popstate', moved); };
    },
    go(step, how = 'push') {
      const next = hrefOf(step);
      if (next !== `${page.location.pathname}${page.location.search}${page.location.hash}`) {
        if (how === 'push') page.history.pushState({}, '', next);
        else page.history.replaceState({}, '', next);
      }
      moved();
    },
    hrefOf,
  };
}
