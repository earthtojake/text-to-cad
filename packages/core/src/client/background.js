import { DEFAULT_VIEWPORT_BACKGROUND, normalizeViewportBackground } from '../lib/viewportTheme.js';

/** The saved Background, shared by a page's loading frame and its model viewer. */
export function createBackgroundSetting(read, write) {
  let saved = DEFAULT_VIEWPORT_BACKGROUND;
  let value = saved;
  let revision = 0;
  let writes = Promise.resolve();
  const listeners = new Set();

  function publish(next) {
    if (value === next) return;
    value = next;
    for (const listener of listeners) listener();
  }

  function refresh() {
    const current = ++revision;
    void writes.then(read).then(settings => {
      if (current !== revision) return;
      saved = normalizeViewportBackground(settings.background?.mode);
      publish(saved);
    }, () => { if (current === revision) publish(saved); });
  }

  return {
    getSnapshot: () => value,
    subscribe(listener) {
      listeners.add(listener);
      if (listeners.size === 1) refresh();
      return () => listeners.delete(listener);
    },
    refresh() {
      if (listeners.size) refresh();
    },
    update(mode) {
      const current = ++revision;
      publish(mode);
      // The server must see rapid selections in click order. Re-read a write whose answer was lost.
      writes = writes.then(() => write(mode)).then(settings => {
        saved = normalizeViewportBackground(settings.background?.mode);
        if (current === revision) publish(saved);
      }, () => { if (current === revision) refresh(); });
    },
  };
}
