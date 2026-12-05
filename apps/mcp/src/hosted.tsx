import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { provideXbfLookEnvironment } from '@cad/core/client';
import Notice, { noticeTranslator } from './Notice';
import { createChannel, declaresServerTools } from './host/channel';
import { lookEnvironment } from './host/look';
import { createServer } from './host/server';
import { followHostTheme, stopFollowingHostTheme } from './host/theme';
import type { CadShell } from './host/shell';
import HostedConnection from './hosted/HostedConnection';
import { HOSTED_PROTOCOL, readHostedLaunch } from './hosted/launch';
import './styles.css';

// The CAD app the hosted service's MCP server serves through its `cad_http` (`GET /app`), loaded by the same shell
// the computer's `cad mcp` serves (`host/shell.ts`): one module, built beside the computer's app (`npm run
// build:hosted`, `vite.hosted.config.mjs`, into `dist/hosted/app.js`). It shows one document of the account, or a
// share (`hosted/HostedView.tsx`).
provideXbfLookEnvironment(lookEnvironment);

const element = document.getElementById('root');
if (!element) throw new Error('Missing #root mount point.');
const root = createRoot(element, { onCaughtError: (error, info) => { console.error(error, info.componentStack); } });
globalThis.__cadApp = { unmount: () => root.unmount() };

function start(shell: CadShell) {
  const { bridge, result } = shell;
  const say = noticeTranslator(bridge.hostContext.locale);
  followHostTheme(bridge);
  const opened = readHostedLaunch(result);
  if (!opened) {
    const protocol = (result.structuredContent?.launch as { protocol?: unknown } | undefined)?.protocol;
    root.render(<Notice title={say('cad.updated.title')} message={say('cad.updated.message')} t={say}
      details={`view hosted/${HOSTED_PROTOCOL} · launch ${String(protocol)}`} />);
    return;
  }
  stopFollowingHostTheme();
  // Whether the host carries this page's calls to the server: what it declared, until a call says (`host/channel.ts`).
  const channel = createChannel(declaresServerTools(bridge.hostCapabilities));
  // The hosted server's calls carry the account's token, which the host holds: the page has no capability of its own.
  const server = createServer(bridge, '', channel);
  root.render(<StrictMode><HostedConnection bridge={bridge} server={server} channel={channel} launch={opened.launch}
    address={opened.address} /></StrictMode>);
}

const shell = globalThis.__cadShell;
if (!shell) root.render(<Notice title="CAD" message={noticeTranslator()('cad.outsideAgent')} t={noticeTranslator()} />);
else start(shell);
