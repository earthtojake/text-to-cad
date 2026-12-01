import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createCrashReporter, listenForCrashes, provideXbfLookEnvironment, type CadPageCrash } from '@cad/core/client';
import { version } from '../package.json';
import Connection from './Connection';
import Notice, { noticeTranslator } from './Notice';
import type { HostContext } from './host/bridge';
import { appCapability } from './host/capability';
import { createChannel, declaresServerTools } from './host/channel';
import { createServer, PROTOCOL } from './host/server';
import { lookEnvironment } from './host/look';
import { createTunnelFetch, createTunnelWorkspace } from './host/tunnel';
import type { CadShell } from './host/shell';
import './styles.css';

// The page's crashes -- an error nothing caught, or one a view's boundary caught -- told to the CAD
// app's server for its telemetry (`cad_server/analytics.py`), each once a page and never its message.
// There is no way to the server until the host has answered (`start`): until then they wait. A frame
// names its chunk, which the page's loader made a blob URL of and kept which is which (vite.config.mjs).
const waiting: CadPageCrash[] = [];
let sendCrash = (crash: CadPageCrash) => { waiting.push(crash); };
const chunkOf = (url: string) => (globalThis as { __cadChunks?: Record<string, string> }).__cadChunks?.[url] ?? '<?>';
const reportCrash = createCrashReporter(crash => sendCrash(crash), { fileOf: chunkOf });
listenForCrashes(reportCrash);

// A kernel document's regular modes are drawn in the page's own look, its environment image inlined in this build
// (`host/look.ts`): nothing is asked of the engine for it.
provideXbfLookEnvironment(lookEnvironment);

// The notices this page shows itself, before a view knows the person's language setting: in the
// host's locale once it has said one, else the frame's browser languages.
let hostLocale: string | undefined;
const say = (key: string, params?: Record<string, unknown>) => noticeTranslator(hostLocale)(key, params);

const element = document.getElementById('root');
if (!element) throw new Error('Missing #root mount point.');
const root = createRoot(element, {
  onUncaughtError: error => {
    reportCrash(error);
    root.render(<Notice title={say('cad.stopped.title')} message={say('cad.stopped.message')} details={error instanceof Error ? `${error.name}: ${error.message}` : String(error)} t={say} />);
  },
  // Logged as React logs one, and counted: the page went on, with the view's "could not display".
  onCaughtError: (error, info) => { console.error(error, info.componentStack); reportCrash(error, { handled: true }); },
});
// The shell that loaded this page takes it down to load the engine's next release in its place (an update).
globalThis.__cadApp = { unmount: () => root.unmount() };

function applyTheme(context: HostContext) {
  const dark = context.theme === 'dark';
  document.documentElement.classList.toggle('dark', dark);
  document.documentElement.style.colorScheme = dark ? 'dark' : 'light';
}

/**
 * Started by the shell a host keeps (`host/shell.ts`), which greeted the host and read the launch: its
 * bridge is this page's.
 */
async function start(shell: CadShell) {
  const { bridge, launch, result } = shell;
  bridge.onHostContext(applyTheme);
  bridge.onHostContext(context => { hostLocale = context.locale || hostLocale; });
  try {
    applyTheme(bridge.hostContext);
    hostLocale = bridge.hostContext.locale || hostLocale;
    // The page starts on its launch alone: the launch carries what the server is (its protocol,
    // version and platform). One from another build -- a tab the host restored after another release
    // was installed -- says so: this page reads only its own protocol's.
    if (launch.protocol !== PROTOCOL) {
      root.render(<Notice title={say('cad.updated.title')} message={say('cad.updated.message')} t={say} details={`view ${PROTOCOL} · launch ${launch.protocol}${launch.version ? ` (${launch.version})` : ''}`} />);
      return;
    }
    // Whether the host carries this page's calls to CAD's server: what it declared, until a call says
    // (`host/channel.ts`). A host that refuses them all gets the viewer's page instead.
    const channel = createChannel(declaresServerTools(bridge.hostCapabilities));
    // The page's capability, from the launch (`host/capability.ts`). With none, nothing it asks CAD's
    // server can be answered: the view says it cannot connect, and links the page.
    const token = appCapability(result);
    if (!token) channel.refusedCapability('capability');
    const server = createServer(bridge, token ?? '', channel);
    // The page's crashes, told to the engine for its telemetry where it counts usage (what the launch said it does).
    const reporting = createTunnelWorkspace(createTunnelFetch(server), { server: launch.server ?? null });
    sendCrash = crash => reporting.activity({ crash });
    waiting.splice(0).forEach(sendCrash);
    root.render(<StrictMode><Connection bridge={bridge} server={server} channel={channel} launch={launch} /></StrictMode>);
  } catch (error) {
    root.render(<Notice title={say('cad.couldNotOpenTitle')} message={error instanceof Error ? error.message : String(error)} details={`CAD ${version}`} t={say} />);
  }
}

// Outside the shell (`dist/index.html` opened as it is, a build kept for its source maps), nothing greeted a host.
const shell = globalThis.__cadShell;
if (!shell) root.render(<Notice title="CAD" message={say('cad.outsideAgent')} t={say} />);
else void start(shell);
