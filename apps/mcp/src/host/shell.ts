/**
 * The CAD app as a host keeps it: a small page that loads the CAD app the engine serves, so a page a
 * host cached runs the engine's release, not its own.
 *
 * Hosts may keep a UI resource by its URI (OpenAI's guidance makes the URI the cache key; Claude
 * Desktop keeps a thread's page until it restarts), so the resource is this shell, and the app is
 * the engine's (`GET /app`: the app's code as one module, `cad/_mcp/ui.py`). The shell
 * greets the host and waits for the launch, as the app did (`host/bridge.ts`), then reads the app
 * through the call the host carries back to CAD's server (`cad_http`, in parts as the tunnel sends
 * long bodies); imports it, and hands it what it greeted: `globalThis.__cadShell` (its bridge, the
 * launch and its result), which the app starts on (`main.tsx`). After an update the app asks the
 * shell to load the engine's app again (`reload`), in place: the new release's.
 *
 * CAD's server answers that call whatever capability it carries (the app's code is the file every install of its
 * release ships), so a view drawn again from a result whose capability the server no longer takes still loads the
 * app, which asks for its launch again (`host/resume.ts`). Where the host refuses the call, or a server of an earlier
 * release refuses it for its capability, the app cannot be loaded, so the shell says what the app's own notice says
 * (`unconnected`): this chat cannot connect to CAD's engine, or CAD no longer recognizes this view, and the browser
 * page of what it was to show.
 */
import { resolveLocale } from '@cad/ui/i18n/locale';
import words from 'virtual:cad-shell-words';
import { version } from '../../package.json';
import { createBridge, HostError, type Bridge, type ToolResult } from './bridge';
import { declaresOpenLinks } from './channel';
import { ANOTHER_BODY, FIRST_PART, partOf, replyBody, TUNNEL_ORIGIN, wholeOfParts, type TunnelReply } from './parts';
import { readLaunch, toolText, type Launch, type Refusal } from './server';
import noticeCss from '../notice.css?inline';
import { appCapability } from './capability';
import { OPEN_IN_VIEWER, refusalOf, unreachableKey, viewerPage } from './unreachable.js';

/** The engine's route that serves the CAD app's code (`cad/_viewer/http_app.py`). */
export const APP_ROUTE = '/app';

export interface CadShell {
  bridge: ReturnType<typeof createBridge>;
  launch: Launch;
  result: ToolResult;
  /**
   * The engine's CAD app loaded again, in place of the one running (`globalThis.__cadApp`): after an update, the new
   * release's. A shell from before it has none.
   */
  reload?(): Promise<void>;
}

declare global {
  // eslint-disable-next-line no-var
  var __cadShell: CadShell | undefined;
  // eslint-disable-next-line no-var
  var __cadApp: { unmount(): void } | undefined;
}

/**
 * The CAD app's code through the call the host carries to CAD's server: its first part, then the rest a range at a
 * time, read as the tunnel reads any long body (`host/parts.ts`).
 */
export async function viaTunnel(bridge: Pick<CadShell['bridge'], 'callTool'>, token: string): Promise<string> {
  const ask = async (range: string, etag?: string): Promise<TunnelReply> => {
    const headers: Record<string, string> = { 'x-cad-app': token, range, ...(etag ? { 'if-range': etag } : {}) };
    const result = await bridge.callTool('cad_http', { method: 'GET', url: `${TUNNEL_ORIGIN}${APP_ROUTE}`, headers, body: '' },
      { timeoutMs: 120_000 });
    // A server of an earlier release refused the shell's capability (none, or not its own): it cannot connect.
    const refused = refusalOf(result);
    if (refused) throw new Unconnected(refused);
    if (result.isError) throw new Error(toolText(result, 'CAD could not load its app.'));
    return result.structuredContent as unknown as TunnelReply;
  };
  const first = await ask(FIRST_PART);
  if (first.status === 200) return new TextDecoder().decode(await replyBody(first));
  if (!partOf(first)) throw new Error(`CAD could not load its app (HTTP ${first.status}).`);
  try {
    return await wholeOfParts(first, ask).text();
  } catch (error) {
    if (error instanceof TypeError && error.message === ANOTHER_BODY) throw new Error('CAD could not load its app: it changed while it was read.');
    throw error;
  }
}

/**
 * The view's chat carries none of its calls to CAD's server (the host refused the call itself), or the
 * server refused the view's capability. The shell then says so (`unconnected`).
 */
export class Unconnected extends Error {
  /** Where CAD's server answered and refused the card's capability, why (`host/unreachable.js`'s `refusalOf`). */
  readonly refused: Refusal | null;
  constructor(refused: Refusal | null = null) {
    super('This chat cannot connect to CAD\'s engine.');
    this.name = 'Unconnected';
    this.refused = refused;
  }
}

/** The engine's CAD app, read and imported: its module starts it on `globalThis.__cadShell`. */
export async function loadApp(shell: Pick<CadShell, 'bridge' | 'result'>, read: typeof viaTunnel = viaTunnel): Promise<void> {
  let code: string;
  try {
    code = await read(shell.bridge, appCapability(shell.result) ?? '');
  } catch (error) {
    // A host that refuses the call itself carries none.
    if (error instanceof HostError && error.kind === 'refused') throw new Unconnected();
    throw error;
  }
  const url = URL.createObjectURL(new Blob([code], { type: 'text/javascript' }));
  await import(/* @vite-ignore */ url);
}

/** The notice's look (`notice.css`), once in the page: the shell has no stylesheet of its own. */
function styleNotices(): void {
  if (document.getElementById('cad-notice-style')) return;
  const style = document.createElement('style');
  style.id = 'cad-notice-style';
  style.textContent = noticeCss;
  document.head.append(style);
}

/** Show `notice` (a `.cad-notice`, `notice.css`) as the whole page. */
function showNotice(notice: HTMLElement, root: HTMLElement | null = document.getElementById('root')): void {
  if (!root) return;
  styleNotices();
  root.replaceChildren(notice);
}

/** A notice of one line: the shell's own words, or why the app could not be loaded. */
export function say(message: string) {
  const notice = document.createElement('div');
  notice.className = 'cad-notice';
  notice.setAttribute('role', 'alert');
  const body = document.createElement('div');
  body.className = 'cad-notice-body';
  const line = document.createElement('p');
  line.className = 'cad-notice-line';
  line.textContent = message;
  body.append(line);
  notice.append(body);
  showNotice(notice);
}

/**
 * What the card shows where it cannot connect (`Unconnected`), as the app's notice shows it
 * (`Notice.tsx`'s `Unreachable`): the line in the host's language (its locale, else the frame's
 * languages), and the viewer's page of what the card was to show, opened through the host where it
 * opens links (`ui/open-link`), else as an ordinary link in a new window.
 */
export function unconnected(bridge: Pick<Bridge, 'hostContext' | 'hostCapabilities' | 'request'>, launch: Launch,
  root: HTMLElement | null = document.getElementById('root'), refused: Refusal | null = null): void {
  if (!root) return;
  const languages = typeof navigator === 'undefined' ? [] : (navigator.languages ?? [navigator.language]);
  const said = words[resolveLocale([bridge.hostContext.locale, ...languages])] ?? words.en;
  const t = (key: string) => said[key] ?? words.en[key] ?? key;
  const page = viewerPage(launch);
  document.documentElement.style.colorScheme = bridge.hostContext.theme === 'dark' ? 'dark' : 'light';
  // The app's notice (`Notice.tsx`'s `Unreachable`), element for element, in the same look (`notice.css`).
  const notice = document.createElement('div');
  notice.className = 'cad-notice';
  notice.setAttribute('role', 'alert');
  notice.dataset.cadUnreachable = '';
  const body = document.createElement('div');
  body.className = 'cad-notice-body';
  const line = document.createElement('p');
  line.className = 'cad-notice-line';
  line.textContent = t(unreachableKey(Boolean(page), launch.page === 'viewer', refused));
  body.append(line);
  if (page) {
    const open = document.createElement('a');
    Object.assign(open, { href: page, target: '_blank', rel: 'noopener noreferrer', textContent: t(OPEN_IN_VIEWER), className: 'cad-notice-button' });
    if (declaresOpenLinks(bridge.hostCapabilities)) {
      open.addEventListener('click', event => {
        event.preventDefault();
        void bridge.request('ui/open-link', { url: page }).catch(() => { window.open(page, '_blank', 'noopener,noreferrer'); });
      });
    }
    body.append(open);
  }
  notice.append(body);
  showNotice(notice, root);
}

export async function start() {
  const bridge = createBridge(window.parent);
  // What to show comes as the result of the tool that opened this view.
  const launched = new Promise<{ launch: Launch; result: ToolResult }>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('CAD was given nothing to show.')), 30_000);
    const stop = bridge.onToolResult(result => {
      const launch = readLaunch(result);
      if (!launch && !result.isError) return;
      clearTimeout(timer);
      stop();
      if (launch) resolve({ launch, result }); else reject(new Error(toolText(result, 'CAD could not open that.')));
    });
  });
  await bridge.initialize({ name: 'CAD', version });
  let opened: { launch: Launch; result: ToolResult };
  try {
    opened = await launched;
  } catch (error) {
    say(error instanceof Error ? error.message : String(error)); // the tool's own failure, said in the notice
    return;
  }
  const { launch, result } = opened;
  const shell: CadShell = {
    bridge, launch, result,
    async reload() {
      globalThis.__cadApp?.unmount();
      globalThis.__cadApp = undefined;
      document.getElementById('root')?.replaceChildren();
      await loadApp(shell);
    },
  };
  globalThis.__cadShell = shell;
  try {
    await loadApp(shell);
  } catch (error) {
    if (!(error instanceof Unconnected)) {
      say(error instanceof Error ? error.message : String(error));
      return;
    }
    unconnected(bridge, launch, undefined, error.refused);
  }
}

