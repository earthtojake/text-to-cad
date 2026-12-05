import { useEffect, useRef, useState } from 'react';
import type { Workspace } from '@cad/core/client';

/**
 * The engine under the web page, as its event stream says it (`Workspace.watch`): nothing is asked of it on a timer.
 *
 * - **Gone.** The stream lost it (`connection`, `connected: false`): the page keeps the view as it is, everything it
 *   does by itself working, and is not live (the navbar's mark) until the stream is back. The stream tries again by
 *   itself, waiting longer each time. An engine that answers there and refuses the page's token (another
 *   installation's, one whose link was replaced) is `refused`: no blip, and said over the page; the page's new link,
 *   opened beside it, heals it, its cookie being the tab's too.
 * - **Back.** The stream's first events again: the engine's facts. Another start of it than the one the page loaded
 *   from (`instance`) reloads the page into the same document (its address), once nothing on it is unsaved (`reload`);
 *   the same one answering was a blip: nothing is reloaded, and the page is live again. Either way it catches up: the
 *   stream's first events are the state of everything the page watches, so a document changed meanwhile is read at its
 *   new version, and a place on the home read again (`eventStream.js`).
 * - **Another process.** An engine whose code is another than the one the page loaded against (`identityToken`): a dev
 *   server's rebuild is followed (`follow`: the page reloads into it); any other is never loaded into the tab, and the
 *   page says, as for a refused token, that its link no longer works (`foreign`), for good.
 */
export function useEngine(workspace: Workspace, { follow = false, reload }: { follow?: boolean; reload(): void }) {
  // `gone`: the stream is lost; `refused` and `foreign`: an engine answers that is not this page's.
  const [state, setState] = useState({ gone: false, refused: false, foreign: false });
  const latest = useRef({ follow, reload });
  latest.current = { follow, reload };
  const [baseline] = useState(() => ({ instance: workspace.server.instance, identity: workspace.server.identityToken }));
  useEffect(() => workspace.watch({}, change => {
    if (change.type === 'connection') {
      setState(current => (current.foreign ? current : { ...current, gone: !change.connected, refused: !change.connected && change.refused === true }));
    } else if (change.type === 'engine') {
      const { identityToken, instance } = change.engine;
      if (identityToken && baseline.identity && identityToken !== baseline.identity) {
        if (latest.current.follow) latest.current.reload();
        else setState({ gone: true, refused: false, foreign: true });
        return;
      }
      if (instance && baseline.instance && instance !== baseline.instance) latest.current.reload();
      setState(current => (current.foreign || (!current.gone && !current.refused) ? current : { ...current, gone: false, refused: false }));
    }
  }), [workspace, baseline]);
  return state;
}
