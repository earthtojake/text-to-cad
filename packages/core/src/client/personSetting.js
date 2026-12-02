/**
 * One of the person's settings a view shows live, kept by the server for every CAD view (`/api/v1/settings`):
 * Display's Background, Navigation and Show grid. One store per setting, on the client, so a page's starting frame, its viewer
 * and every renderer read the same value (`getSnapshot`, `subscribe`, the shape `useSyncExternalStore` takes).
 *
 * It reads the settings as its first listener subscribes and again when the client asks (`refresh`: the person came
 * back to the page, where another view may have changed it); every store reads through the client's one shared read,
 * so a page asks once for all of them. A change (`update`) shows at once and is sent in click order; one whose answer
 * is lost is read again.
 *
 * @param {() => Promise<object>} read  The client's shared read of the settings.
 * @param {(value: any) => Promise<object>} write  Keeps a choice, answering the settings as they now are.
 * @param {(settings: object) => any} pick  This setting's value in the settings, normalized (a server before it: the default).
 * @param {any} fallback  The value until the first read answers.
 */
export function createPersonSetting(read, write, pick, fallback) {
  let saved = fallback;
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
      saved = pick(settings ?? {});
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
    update(next) {
      const current = ++revision;
      publish(next);
      // The server must see rapid selections in click order. Re-read a write whose answer was lost.
      writes = writes.then(() => write(next)).then(settings => {
        saved = pick(settings ?? {});
        if (current === revision) publish(saved);
      }, () => { if (current === revision) refresh(); });
    },
  };
}
