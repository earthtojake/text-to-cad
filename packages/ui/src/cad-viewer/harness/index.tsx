import { createRoot } from 'react-dom/client';
import { unavailablePromptContext } from '@cad/core/prompt';
import { createCadClient, createEventStream, createWorkspace } from '@cad/core/client';
import { CadViewer } from '@cad/ui/cad-viewer';
import { createLiveRegistry, createMemoryHistory, RECENTS_PLACE } from '@cad/ui/host';
import { createTabStore, memoryTabRecord } from '@cad/ui/tab-store';

// The viewer a host composes (`CadViewer`), over the core client, the engine's workspace and the engine's one stream of
// events, as the spec's server answers them (`CadViewer.browser.test.mjs`): the home, a project's folder, its
// documents and what a page records of each. The view's history is the memory's, as a page with no address keeps it.
const events = createEventStream({ origin: location.origin });
const client = createCadClient({ origin: location.origin, events });
const workspace = createWorkspace({ origin: location.origin, events });
await workspace.engine.read().catch(() => {});
const tabStore = createTabStore(memoryTabRecord());
const live = createLiveRegistry();
const host = { clipboard: { writeText: async () => {}, writeImage: async () => {} }, promptContext: unavailablePromptContext,
  environment: { colorScheme: 'light' as const } };
// A document the page is asked for by its path is opened by it once and shown by its id, as each app's host does; one
// that will not open is named by its path, so the view says it is not there.
const asked = new URLSearchParams(location.search).get('file') || '';
const first = asked ? await client.documents.open(asked, { keep: true }).then(document => document.id, () => asked) : '';
const history = createMemoryHistory({ document: first, place: RECENTS_PLACE });
// Every document the view went to after its first, in order, by its id (`''` the home).
const shows: string[] = [];
history.subscribe(() => { shows.push(history.current().document); });
Object.assign(window, { cadHarness: { shows } });

createRoot(document.getElementById('root')!).render(<div style={{ width: '100vw', height: '100vh', display: 'flex', flexDirection: 'column' }}>
  <CadViewer client={client} workspace={workspace} history={history} host={host} tabStore={tabStore} live={live} />
</div>);
