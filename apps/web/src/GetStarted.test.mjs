import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { build } from 'esbuild';
import { JSDOM } from 'jsdom';
import { createRequire } from 'node:module';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const temporary = await mkdtemp(join(tmpdir(), 'text-to-cad-web-started-'));
const output = join(temporary, 'started.mjs');
await build({
  stdin: { contents: `export {GetStarted, pageGuide, CONNECT_ID} from './GetStarted.tsx';
    export {act,createElement} from 'react'; export {createRoot} from 'react-dom/client';`, resolveDir: fileURLToPath(new URL('.', import.meta.url)) },
  bundle: true, platform: 'node', format: 'esm', jsx: 'automatic', outfile: output, loader: { '.css': 'empty', '.svg': 'dataurl' },
  banner: { js: `import {createRequire} from 'node:module'; const require=createRequire(import.meta.url);` },
  plugins: [{ name: 'react-external', setup(plugin) {
    plugin.onResolve({ filter: /^react(?:\/|$)|^react-dom(?:\/|$)/ }, args => ({
      path: args.kind.startsWith('require') ? require.resolve(args.path) : pathToFileURL(require.resolve(args.path)).href,
      external: true,
    }));
  } }],
});
const { window } = new JSDOM('<div id="root"></div>', { url: 'https://cad.example/home', pretendToBeVisual: true });
const copied = [];
Object.defineProperty(window.navigator, 'clipboard', { configurable: true, value: { writeText: async text => { copied.push(text); } } });
for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, HTMLElement: window.HTMLElement,
  Element: window.Element, Node: window.Node, MutationObserver: window.MutationObserver, getComputedStyle: window.getComputedStyle.bind(window),
  DocumentFragment: window.DocumentFragment, Event: window.Event, CustomEvent: window.CustomEvent, NodeFilter: window.NodeFilter, requestAnimationFrame: window.requestAnimationFrame.bind(window),
  cancelAnimationFrame: window.cancelAnimationFrame.bind(window), IS_REACT_ACT_ENVIRONMENT: true })) {
  Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
}

// The page before the modules: what opens over the page (the steps' dialog) finds its document as it loads.
const { GetStarted, pageGuide, CONNECT_ID, act, createElement, createRoot } = await import(pathToFileURL(output).href);
after(() => rm(temporary, { recursive: true, force: true }));

// A guide as the service's page carries one: two chat apps and three coding agents a page names, and two it does not.
const ADDRESS = 'https://connect.example.test/mcp';
const ASK = 'Design a phone stand. Build it on cad.fun and show it to me.';
const LOGIN = 'cad login https://example.test';
const signedIn = { title: 'Sign in to cad.fun', text: 'It shows a code.', copy: [{ text: LOGIN, label: 'Copy the sign-in command', prompt: '$' }] };
const asked = { title: 'Ask for a model', text: 'It builds it on your computer. `cad push FILE` puts it in your account.' };
const coding = (id, name, command) => ({ id, name, kind: 'coding', icon: id, tab: true, title: `Set up cad.fun in ${name}`,
  action: { kind: 'send', to: name, text: `Set up text-to-cad.\n1. Run \`${command}\`.\n2. Sign in: run \`${LOGIN}\`.` },
  ask: { to: name, text: `Design a phone stand, then run \`cad push\` on its file.\nIf you have no skills yet:\n1. Run \`${command}\`.\n2. Sign in: run \`${LOGIN}\`.` },
  steps: [{ title: 'Install the plugin', route: true, text: 'In a terminal:', copy: [{ text: command, label: 'Copy the command', prompt: '$' }] }, signedIn, asked] });
const guide = { service: 'cad.fun', address: ADDRESS, agents: [
  { id: 'claude', name: 'Claude', kind: 'chat', icon: 'claude-code', tab: true, title: 'Connect cad.fun to Claude',
    action: { kind: 'open', label: 'Add cad.fun to Claude', short: 'Add to Claude', href: `https://claude.example.test/connectors?url=${encodeURIComponent(ADDRESS)}` },
    ask: { to: 'Claude', text: ASK, open: { label: 'Ask Claude to make a model', href: `https://claude.example.test/new?q=${encodeURIComponent(ASK)}` } },
    steps: [{ title: 'Add a custom connector', text: 'Paste this address:', copy: [{ text: ADDRESS, label: 'Copy the address' }] }, { title: 'Connect and sign in' }] },
  coding('claude-code', 'Claude Code', 'claude plugin install y'),
  { id: 'chatgpt', name: 'ChatGPT', kind: 'chat', icon: 'codex', tab: true, title: 'Connect cad.fun to ChatGPT',
    action: { kind: 'steps', label: 'Add cad.fun to ChatGPT', short: 'Add to ChatGPT' }, ask: { to: 'ChatGPT', text: ASK },
    steps: [{ title: 'Add a custom server', text: 'Paste this address:', copy: [{ text: ADDRESS, label: 'Copy the address' }] }, { title: 'Sign in' }] },
  { id: 'codex', name: 'Codex', kind: 'coding', icon: 'codex', tab: true, title: 'Add text-to-cad to Codex',
    action: { kind: 'open', label: 'Add text-to-cad to Codex', short: 'Add to Codex', href: 'https://directory.example.test/plugin' },
    ask: { to: 'Codex', text: 'Design a phone stand, then run `cad push` on its file.' },
    steps: [
      { title: 'Add the plugin', route: true, text: "text-to-cad is in Codex's plugin directory.", link: { label: "Open Codex's plugin directory", href: 'https://directory.example.test/plugin' } },
      { title: "Or install it from text-to-cad's repository", route: true, copy: [{ text: 'codex plugin add y', label: 'Copy the commands', prompt: '$' }] },
      { title: 'Sign in to cad.fun', text: 'Send Codex this:', copy: [{ text: `Sign in to cad.fun: run \`${LOGIN}\`.`, label: 'Copy the sign-in prompt', lines: true }] },
      asked,
    ] },
  coding('cursor', 'Cursor', 'git clone z'),
  { id: 'typed', name: 'Typed', kind: 'coding', icon: null, tab: false, title: 'Add text-to-cad to Typed',
    action: { kind: 'steps', label: 'Add text-to-cad to Typed', short: 'Add to Typed' }, ask: { to: 'Typed', text: 'Design a phone stand.' },
    steps: [{ title: 'Add the plugin', route: true, text: 'Type this inside Typed:', copy: [{ text: '/plugins install z', label: 'Copy the command' }] }, asked] },
  { id: 'another', name: 'Another chat app', kind: 'chat', icon: null, tab: false, title: 'Connect cad.fun to another app',
    action: { kind: 'steps', label: 'Add cad.fun to your app', short: 'Add to your app' }, ask: { to: 'your app', text: ASK },
    steps: [{ title: "Open your app's settings" }, { title: 'Connect and sign in' }] },
] };

async function shown() {
  const element = window.document.getElementById('root');
  const root = createRoot(element);
  await act(async () => { root.render(createElement(GetStarted, { guide })); });
  return { element, close: () => act(async () => { root.unmount(); }) };
}
const press = (node, type = 'click') => act(async () => { node.dispatchEvent(new window.MouseEvent(type, { bubbles: true, cancelable: true, button: 0 })); });
const choose = (element, name) => press([...element.querySelectorAll('[role=tab]')].find(tab => tab.textContent === name), 'mousedown');
const text = node => node.textContent.replace(/\s+/g, ' ').trim();

test('the page carries the guide as JSON, and what is not one is none', () => {
  assert.equal(pageGuide(window.document), null);
  const script = window.document.createElement('script');
  script.type = 'application/json';
  script.id = CONNECT_ID;
  script.textContent = JSON.stringify(guide).replace(/</g, '\\u003c');
  window.document.head.append(script);
  assert.deepEqual(pageGuide(window.document), guide);
  script.textContent = '{"agents":[]}';
  assert.equal(pageGuide(window.document), null);
  script.remove();
});

test('the screen is the logo, its heading, the named apps as tabs, and the two steps in order: connect, then ask', async () => {
  const { element, close } = await shown();
  assert.equal(text(element.querySelector('h1')), 'Get started');
  assert.equal(element.querySelector('[data-started-logo] img').getAttribute('src'), '/brand/cadfun-word-animated.svg');
  assert.equal(element.querySelector('[data-started-logo] source[media="(prefers-reduced-motion: reduce)"]').getAttribute('srcset'), '/brand/cadfun-word.svg');
  assert.deepEqual([...element.querySelectorAll('[role=tab]')].map(tab => [tab.textContent, tab.getAttribute('aria-selected')]),
    [['Claude', 'true'], ['Claude Code', 'false'], ['ChatGPT', 'false'], ['Codex', 'false'], ['Cursor', 'false']]);
  assert.equal(text(element.querySelector('[data-started-other]')), 'Other');
  // A chat app: its connector by the app's own screen, then the first prompt, to copy or to open in a new chat.
  assert.deepEqual([...element.querySelectorAll('[data-started-step]')].map(step => text(step.querySelector('h2'))), ['1Connect your agent', '2Ask it for a model']);
  const connect = element.querySelector('[data-started-connect]');
  assert.equal(text(connect), 'Add cad.fun to Claude');
  assert.equal(connect.getAttribute('href'), guide.agents[0].action.href);
  const ask = element.querySelector('[data-started-ask]');
  assert.equal(text(ask), 'Ask Claude to make a model');
  assert.equal(ask.getAttribute('href'), guide.agents[0].ask.open.href);
  assert.equal(text(element.querySelector('[data-started-prompt] p')), 'Copy and send this to Claude');
  await press(element.querySelector('[data-started-prompt] [data-started-copy]'));
  assert.deepEqual(copied, [ASK]);
  assert.equal(text(element.querySelector('[data-started-prompt] [data-started-copy]')), 'Copied');
  assert.equal(text(element.querySelector('[data-started-arrives]')), 'Your model shows up here as soon as your agent has built it.');
  await close();
});

test('a coding agent has the one prompt, which sets it up and asks for the model; an app that lists the plugin, the two steps', async () => {
  const { element, close } = await shown();
  await choose(element, 'Claude Code');
  assert.equal(element.querySelector('[data-started-agent]').dataset.startedAgent, 'claude-code');
  assert.equal(element.querySelectorAll('[data-started-step]').length, 0);
  assert.equal(text(element.querySelector('[data-started-prompt] p')), 'Copy and send this to Claude Code');
  const prompt = text(element.querySelector('[data-started-prompt] code'));
  for (const said of ['Design a phone stand', '`cad push`', 'claude plugin install y', '`cad login https://example.test`']) assert.ok(prompt.includes(said), said);
  await choose(element, 'Codex');
  assert.equal(element.querySelector('[data-started-connect]').getAttribute('href'), 'https://directory.example.test/plugin');
  assert.equal(element.querySelectorAll('[data-started-step]').length, 2);
  assert.equal(element.querySelector('[data-started-ask]'), null);
  // The app's steps open over the page.
  await press(element.querySelector('[data-started-how]'));
  await act(async () => { await new Promise(r => setTimeout(r, 100)); });
  const steps = window.document.querySelector('[data-started-steps="codex"]');
  assert.deepEqual([...steps.querySelectorAll('h3')].map(text), ['Add the plugin', "Or install it from text-to-cad's repository", 'Sign in to cad.fun', 'Ask for a model']);
  assert.ok(text(steps).includes('codex plugin add y'));
  // Closed, the keyboard is back on what opened them.
  await press([...steps.querySelectorAll('button')].find(button => text(button) === 'Close'));
  await act(async () => { await new Promise(r => setTimeout(r, 100)); });
  assert.equal(window.document.querySelector('[data-started-steps]'), null);
  assert.equal(window.document.activeElement, element.querySelector('[data-started-how]'));
  await close();
});
