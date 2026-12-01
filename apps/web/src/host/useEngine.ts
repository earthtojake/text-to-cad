import { useEffect, useRef, useState } from 'react';
import type { Workspace } from '@cad/core/client';

/**
 * The engine under the web page, as its event stream says it (`Workspace.watch`): nothing is asked of it on a timer.
 *
 * - **Gone.** The stream lost it (`connection`, `connected: false`): the page says its engine is gone over the view,
 *   which stays as it was. The stream tries again by itself, waiting longer each time; an engine that answers there and
 *   refuses the page's token (another installation's, one whose link was replaced) is `refused`, still gone: the page's
 *   new link, opened beside it, heals it, its cookie being the tab's too.
 * - **Back.** The stream's first events again: the engine's facts. Another start of it than the one the page loaded
 *   from (`instance`) reloads the page into the same document (its address), once nothing on it is unsaved (`reload`);
 *   the same one answering was a blip: nothing is reloaded.
 * - **Another process.** An engine whose code is another than the one the page loaded against (`identityToken`): a dev
 *   server's rebuild is followed (`follow`: the page reloads into it); any other is never loaded into the tab, and the
 *   page says its engine is gone (`foreign`), for good.
 */
export function useEngine(workspace: Workspace, { follow = false, reload }: { follow?: boolean; reload(): void }) {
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
