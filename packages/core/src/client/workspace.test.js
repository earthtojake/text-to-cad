// A service's workspace: the home read a place at a time with one row, its changes by `POST /api/home`, a document
// deleted, the settings, the service itself and a person's feedback, and a member for each feature it has (a computer's actions, Open in,
// the projects, the update, usage, an account), null for each it has not -- each at its route -- and what changes,
// heard on the host's events port and never asked on a timer: every revision of a place is told to whoever watches it,
// the workspace keeping nothing of a place. Against a stand-in engine (a fetch) and a stand-in events port.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createWorkspace } from './workspace.js';

const ID = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
const ROW = { id: ID, kind: 'step', name: 'bracket.step', path: 'C:/work/bracket.step', project: { id: 'p1', path: 'bracket.step' },
  folder: false, gone: false, version: 'v1', size: 10, updated: 5, opened: 6, starred: false, picture: '77', parts: 3 };
const SERVER = { instance: 'i1', identityToken: 't1', release: '0.12.0', update: null, notices: [], platform: 'win32',
  features: { computer: { pick: true, pickAny: false, reveal: true, link: true }, openIn: {}, projects: {}, previews: {}, update: {}, usage: {},
    feedback: {} } };
const ACCOUNT = { home: '/home', manage: '/account', read: '/v1/account', signin: '/signin', signout: '/signout', report: '/report',
  contact: 'contact@service.test', guide: '/site/connect.json', install: '/install' };
const HOSTED = { ...SERVER, platform: null, features: { account: ACCOUNT, tasks: {}, feedback: {} } };

/** An engine at `http://one.test`: each request noted, each answered by `answer(url, options)`. */
function engine(answer) {
  const asked = [];
  const fetch = async (url, options = {}) => {
    const address = new URL(url);
    asked.push([options.method || 'GET', address.pathname + address.search, options.body ? JSON.parse(options.body) : null, options.headers?.['x-cad-viewer'] ?? null]);
    return answer(address, options);
  };
  return { asked, fetch };
}

/** An events port a test speaks through. */
function port() {
  const subscriptions = new Set();
  return {
    subscriptions,
    subscribe(watched, onEvent) { const entry = { watched, onEvent }; subscriptions.add(entry); return () => subscriptions.delete(entry); },
    say(event, data) { for (const { onEvent } of [...subscriptions]) onEvent({ event, data }); },
  };
}

test('the features the service has are the data it said, null for each it did not name; a member is null where its feature is', () => {
  const workspace = createWorkspace({ server: SERVER, fetch: async () => { throw new Error('nothing is asked'); } });
  assert.deepEqual(JSON.parse(JSON.stringify(workspace.server.features)), { ...SERVER.features, account: null, tasks: null });
  assert.equal(workspace.server.platform, 'win32');
  assert.deepEqual(Object.keys(workspace.server).sort(), ['features', 'identityToken', 'instance', 'notices', 'platform', 'release',
    'update'], 'what the page reads of the engine, and nothing else');
  assert.deepEqual([workspace.computer, workspace.openIn, workspace.projects, workspace.update, workspace.usage, workspace.feedback].map(Boolean),
    [true, true, true, true, true, true]);
  assert.equal(workspace.account, null);
  assert.equal(workspace.computer, workspace.computer, 'a member is one object while the service says the same');
  // A computer says which of its actions it has: one it has not is null, and no chooser is no chooser of either.
  const bare = createWorkspace({ server: { features: { computer: { pickAny: true } } } });
  assert.deepEqual({ ...bare.server.features.computer }, { pick: false, pickAny: false, reveal: false, link: false });
  assert.deepEqual([bare.computer.pick, bare.computer.pickAny, bare.computer.reveal, bare.computer.link], [null, false, null, null]);
  assert.deepEqual([bare.openIn, bare.projects, bare.update, bare.usage, bare.account, bare.feedback], [null, null, null, null, null, null]);
  // A hosted service: an account and nothing of a computer's; a service that says nothing has no feature.
  const hosted = createWorkspace({ server: HOSTED });
  assert.deepEqual([hosted.computer, hosted.openIn, hosted.projects, hosted.update, hosted.usage], [null, null, null, null, null]);
  assert.deepEqual([hosted.account.home, hosted.account.manage, hosted.account.contact, hosted.account.install],
    ['/home', '/account', 'contact@service.test', '/install']);
  assert.deepEqual(Object.values(createWorkspace({ server: null }).server.features), Array(9).fill(null));
  // Feedback is named only to whoever may send one: a visitor of a hosted document is told no such thing.
  const visitor = createWorkspace({ server: { ...HOSTED, features: { account: ACCOUNT, tasks: {} } } });
  assert.equal(visitor.feedback, null);
  assert.notEqual(hosted.feedback, null);
});

test('what the service has is read again: a member comes and goes with its feature', async () => {
  let said = HOSTED;
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: async () => Response.json(said) });
  assert.equal(workspace.account, null, 'nothing said yet');
  await workspace.engine.read();
  assert.equal(workspace.account.home, '/home');
  assert.equal(workspace.computer, null);
  said = SERVER;
  await workspace.engine.read();
  assert.deepEqual([workspace.account, typeof workspace.computer.pick], [null, 'function']);
});

test('a place is one read with the engine\'s row; a search sends its words and answers no revision', async () => {
  const { asked, fetch } = engine(address => Response.json({ place: address.searchParams.get('place'), q: address.searchParams.get('q'),
    rows: [ROW], recent: [], projects: [{ id: 'p1', name: 'work', root: 'C:/work', created: 1, opened: 2, missing: false }], truncated: false,
    revision: address.searchParams.get('q') ? null : 'r1' }));
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER });
  const read = await workspace.home('project/p1');
  assert.deepEqual({ ...read.rows[0], project: { ...read.rows[0].project } }, ROW);
  assert.equal(read.revision, 'r1');
  assert.equal(read.projects[0].root, 'C:/work');
  const search = await workspace.home('recents', { q: '  arm  bracket ' });
  assert.equal(search.revision, null);
  // A hosted service's row: whether it is shared, its name in the account, and a takedown where there is one.
  const hosted = createWorkspace({ origin: 'http://one.test', server: SERVER, fetch: async () => Response.json({ place: 'recents', q: null,
    rows: [{ ...ROW, shared: false, location: 'parts/arm.xbf', takenDown: { reason: 'copyright', at: 7.5 } }, { ...ROW, shared: true, takenDown: null }],
    recent: [], projects: [], truncated: false, revision: 'r2' }) });
  const [down, up] = (await hosted.home('recents')).rows;
  assert.deepEqual([down.shared, down.location, { ...down.takenDown }], [false, 'parts/arm.xbf', { reason: 'copyright', at: 7.5 }]);
  assert.equal('takenDown' in up, false);
  assert.deepEqual(asked.map(([method, path]) => [method, path]), [['GET', '/api/home?place=project%2Fp1'], ['GET', '/api/home?place=recents&q=arm++bracket']]);
});

test('each change is POST /api/home by the document\'s id, guarded, and answers its row; a picture names the version read', async () => {
  const { asked, fetch } = engine(() => Response.json({ row: { ...ROW, starred: true } }));
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER });
  assert.equal((await workspace.star(ID, true)).starred, true);
  await workspace.star(ID, false);
  await workspace.opened(ID);
  await workspace.keepPicture(ID, new Blob([new Uint8Array([1, 2, 3])]), 'v1');
  assert.deepEqual(asked.map(([method, path, body, guard]) => [method, path, body, guard]), [
    ['POST', '/api/home', { action: 'star', id: ID }, '1'], ['POST', '/api/home', { action: 'unstar', id: ID }, '1'],
    ['POST', '/api/home', { action: 'opened', id: ID }, '1'],
    ['POST', '/api/home', { action: 'picture', id: ID, png: 'AQID', version: 'v1' }, '1']]);
});

test('the projects, the chooser, Reveal, Open in and the link are the engine\'s /api routes', async () => {
  const { asked, fetch } = engine((address, options) => {
    if (address.pathname === '/api/projects') return Response.json({ project: { id: 'p1', name: 'work', root: 'C:/work' }, made: true }, { status: 201 });
    if (address.pathname.startsWith('/api/projects/')) return Response.json({ projects: [] });
    if (address.pathname === '/api/local/pick') return Response.json(JSON.parse(options.body).any ? { path: 'C:/work', folder: true } : { path: 'C:/work/a.step' });
    if (address.pathname === '/api/local/open-in') return Response.json({ targets: [] });
    if (address.pathname === '/api/local/link') return Response.json({ link: '9.abc', expires: 9 });
    if (address.pathname === '/api/local/open') return Response.json({ error: 'no such app', hint: 'install it' }, { status: 400 });
    if (address.pathname === '/api/local/reveal' && JSON.parse(options.body).path === 'C:/work/b.step') {
      return Response.json({ error: 'No file manager can be opened on this computer.', hint: 'copy the file\'s path and open its folder another way' }, { status: 501 });
    }
    return new Response(null, { status: 204 });
  });
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER });
  assert.deepEqual(await workspace.projects.add('C:/work'), { project: { id: 'p1', name: 'work', root: 'C:/work', created: null, opened: null, missing: false }, made: true });
  assert.deepEqual(await workspace.projects.remove('p1'), []);
  const { computer } = workspace;
  assert.equal(await computer.pick('file'), 'C:/work/a.step');
  assert.equal(await computer.pick('folder', { start: 'C:/' }), 'C:/work/a.step');
  assert.deepEqual(await computer.pick('any'), { path: 'C:/work', folder: true });
  await computer.reveal('C:/work/a.step');
  // A refusal says the engine's words and what it says to do, as Open in's does.
  await assert.rejects(computer.reveal('C:/work/b.step'),
    { message: 'No file manager can be opened on this computer. copy the file\'s path and open its folder another way' });
  assert.deepEqual(await workspace.openIn.apps(ID), { targets: [] });
  await assert.rejects(workspace.openIn.open(ID, 'source', 'x'), /no such app; install it/);
  assert.deepEqual(await computer.link(), { link: '9.abc', expires: 9 });
  assert.deepEqual(asked.map(([method, path, body]) => [method, path, body]), [
    ['POST', '/api/projects', { path: 'C:/work' }], ['DELETE', '/api/projects/p1', null],
    ['POST', '/api/local/pick', {}], ['POST', '/api/local/pick', { folder: true, start: 'C:/' }], ['POST', '/api/local/pick', { any: true }],
    ['POST', '/api/local/reveal', { path: 'C:/work/a.step' }], ['POST', '/api/local/reveal', { path: 'C:/work/b.step' }],
    ['GET', `/api/local/open-in?id=${ID}`, null],
    ['POST', '/api/local/open', { id: ID, target: 'source', app: 'x' }], ['GET', '/api/local/link', null]]);
  assert.ok(asked.every(([, path]) => !path.startsWith('/api/v1/')), 'no request names a version');
});

test('a picture is its address, or its bytes for a page that cannot load the engine\'s; none for a row with none', async () => {
  const { asked, fetch } = engine(() => new Response(new Uint8Array([137, 80])));
  assert.equal(await createWorkspace({ origin: 'http://one.test', fetch, server: SERVER }).picture(ROW),
    `http://one.test/api/documents/${ID}/thumbnail?v=77`);
  const inline = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER, inline: true });
  assert.equal(await inline.picture(ROW), 'data:image/png;base64,iVA=');
  assert.equal(await inline.picture({ ...ROW, picture: null }), null);
  assert.equal(asked.length, 1);
});

test('the settings are read and written as asked, the notices dismissed among them, and their changes heard on the port', async () => {
  let kept = { language: { locale: 'de' }, telemetry: null, whats_new: { seen: ['0.11'], release: '0.12.0' }, notices: { dismissed: ['a'] } };
  const { asked, fetch } = engine((address, options) => {
    if (options.method === 'PUT') {
      const change = JSON.parse(options.body);
      kept = { ...kept, ...(change.language ? { language: change.language } : {}),
        notices: { dismissed: [...new Set([...kept.notices.dismissed, ...(change.notices?.dismissed ?? [])])] } };
    }
    return Response.json(kept);
  });
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER, events });
  assert.deepEqual((await workspace.settings.read()).notices.dismissed, ['a']);
  assert.equal((await workspace.settings.write({ language: { locale: 'fr' } })).language.locale, 'fr');
  assert.deepEqual((await workspace.settings.write({ notices: { dismissed: ['b'] } })).notices.dismissed, ['a', 'b'], 'a notice dismissed is added to what is kept');
  assert.deepEqual((await workspace.settings.read()).notices.dismissed, ['a', 'b']);
  const changes = [];
  workspace.watch({}, change => changes.push(change));
  events.say('settings', { language: { locale: 'it' }, telemetry: null, whats_new: null, notices: { dismissed: [] } });
  assert.deepEqual(changes.map(change => [change.type, change.settings.language.locale]), [['settings', 'it']]);
  // Display's Background, Navigation and Show grid: an engine that keeps none of them (an earlier release's) says their
  // defaults, System, the axis balls and the grid shown, as does one that keeps what is none of the choices; the rest as said.
  const display = ({ background, navigation, grid }) => [background.mode, navigation.gizmo, grid.show];
  assert.deepEqual(display(changes[0].settings), ['system', 'axes', true]);
  events.say('settings', { background: { mode: 'dark' }, navigation: { gizmo: 'cube' }, grid: { show: false } });
  events.say('settings', { background: { mode: 'theme' }, navigation: { gizmo: 'sphere' }, grid: { show: 'no' } });
  assert.deepEqual(changes.slice(1).map(change => display(change.settings)), [['dark', 'cube', false], ['system', 'axes', true]]);
  // The theme: null where the engine keeps none (an earlier release's); its mode null where none is chosen, as where it
  // is none of the three. Whether cad updates itself and whether sharing is on read null where the engine does not say
  // (an earlier release's, or a cad that cannot update itself).
  const rest = ({ theme, auto_update, share }) => [theme && theme.mode, auto_update, share];
  events.say('settings', { theme: { mode: 'dark' }, auto_update: { on: false }, share: { on: true } });
  events.say('settings', { theme: { mode: 'sepia' }, auto_update: null, share: { on: 'yes' } });
  assert.deepEqual([changes[0], ...changes.slice(3)].map(change => rest(change.settings)),
    [[null, null, null], ['dark', { on: false }, { on: true }], [null, null, null]]);
  assert.equal(changes[0].settings.theme, null);
  assert.deepEqual(changes.at(-1).settings.theme, { mode: null });
  // The navbar's Donate and Discord buttons (Settings' Community): null where the engine does not say (both shown),
  // else each shown unless it is said off.
  events.say('settings', { community: { discord: false } });
  events.say('settings', { community: { donate: 'no', discord: true } });
  assert.deepEqual([changes[0], ...changes.slice(-2)].map(change => change.settings.community),
    [null, { donate: true, discord: false }, { donate: true, discord: true }]);
  assert.deepEqual(asked.map(([method, path, body, guard]) => [method, path, body, guard]), [['GET', '/api/settings', null, null],
    ['PUT', '/api/settings', { language: { locale: 'fr' } }, '1'], ['PUT', '/api/settings', { notices: { dismissed: ['b'] } }, '1'],
    ['GET', '/api/settings', null, null]], 'each read asked is asked: nothing is kept here to answer from');
});

/** An engine whose reads of a place wait until a test answers them, in the order they were asked. */
function waitingEngine() {
  const waiting = [];
  const fetch = url => new Promise((resolve, reject) => waiting.push({ url: String(url), resolve, reject }));
  const answer = revision => waiting.shift().resolve(Response.json({ place: 'recents', q: null, rows: [], recent: [], projects: [], truncated: false, revision }));
  const fail = () => waiting.shift().reject(new TypeError('Failed to fetch'));
  return { fetch, answer, fail, waiting };
}
const tick = () => new Promise(resolve => setTimeout(resolve, 0));

test('a watch tells every revision of the places it names as it is said, and the engine as it changes; the workspace keeps nothing of a place', async () => {
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: async () => Response.json({ place: 'recents', revision: 'r1' }), server: SERVER, events });
  const changes = [];
  const stop = workspace.watch({ places: ['recents'] }, change => changes.push(change));
  assert.deepEqual([...events.subscriptions][0].watched, { places: ['recents'] });
  await workspace.home('recents');
  events.say('home', { place: 'recents', revision: 'r1' });
  events.say('home', { place: 'starred', revision: 'x' });
  events.say('home', { place: 'recents', revision: 'r2' });
  assert.deepEqual(changes, [{ type: 'home', place: 'recents', revision: 'r1' }, { type: 'home', place: 'recents', revision: 'r2' }],
    'each said, the one a read answered too: the watcher compares it with the read it shows; never a place it does not name');
  events.say('engine', { instance: 'i2', identityToken: 't2', release: '0.12.1', update: null, notices: [] });
  assert.equal(changes.at(-1).type, 'engine');
  assert.equal(workspace.server.instance, 'i2', 'the engine\'s facts are kept as they are said');
  events.say('connection', { connected: false, refused: true });
  assert.deepEqual(changes.at(-1), { type: 'connection', connected: false, refused: true });
  stop();
  assert.equal(events.subscriptions.size, 0);
});

test('two concurrent reads of one place and two readers of it: each reader hears the revision said after its own read', async () => {
  const events = port();
  const engineReads = waitingEngine();
  const workspace = createWorkspace({ fetch: engineReads.fetch, events });
  const toldA = [];
  const toldB = [];
  workspace.watch({ places: ['recents'] }, change => toldA.push(change.revision));
  workspace.watch({ places: ['recents'] }, change => toldB.push(change.revision));
  // A and B read at once; A's answer is from before the change, B's from after.
  const a = workspace.home('recents');
  const b = workspace.home('recents');
  await tick();
  engineReads.answer('R1');
  events.say('home', { place: 'recents', revision: 'R2' });
  engineReads.answer('R2');
  assert.deepEqual([(await a).revision, (await b).revision], ['R1', 'R2']);
  assert.deepEqual([toldA, toldB], [['R2'], ['R2']], 'both told: A, showing R1, reads again; B, showing R2, has it');
  // One reads past the other: a third read answers R3 before its event lands, and the other reader is still told.
  const c = workspace.home('recents');
  await tick();
  engineReads.answer('R3');
  await c;
  events.say('home', { place: 'recents', revision: 'R3' });
  assert.deepEqual([toldA.at(-1), toldB.at(-1)], ['R3', 'R3']);
});

test('a revision said while a read fails is told all the same, and a watch is told the connection back', async () => {
  const events = port();
  const engineReads = waitingEngine();
  const workspace = createWorkspace({ fetch: engineReads.fetch, events });
  const told = [];
  workspace.watch({ places: ['recents'] }, change => told.push(change.type === 'home' ? change.revision : `connected ${change.connected}`));
  const failing = workspace.home('recents').catch(() => 'failed');
  await tick();
  events.say('home', { place: 'recents', revision: 'R2' });
  engineReads.fail();
  assert.equal(await failing, 'failed');
  events.say('connection', { connected: false });
  events.say('connection', { connected: true });
  assert.deepEqual(told, ['R2', 'connected false', 'connected true']);
});

test('a watch stopped by an earlier watch told the same event is not told it', () => {
  const events = port();
  const workspace = createWorkspace({ events });
  const told = [];
  let stopB = () => {};
  workspace.watch({ places: ['recents'] }, () => { told.push('A'); stopB(); });
  stopB = workspace.watch({ places: ['recents'] }, () => told.push('B'));
  // A port that hands its subscribers the event from a copy taken before any was told.
  const subscribers = [...events.subscriptions];
  for (const { onEvent } of subscribers) onEvent({ event: 'home', data: { place: 'recents', revision: 'R2' } });
  assert.deepEqual(told, ['A']);
});

test('a watch that names nothing subscribes the port with nothing named, and still hears the engine and the settings', () => {
  const events = port();
  const told = [];
  createWorkspace({ server: SERVER, events }).watch({}, change => told.push(change.type));
  assert.deepEqual([...events.subscriptions][0].watched, { places: [] });
  events.say('engine', { instance: 'i2' });
  events.say('settings', {});
  events.say('home', { place: 'recents', revision: 'r' });
  assert.deepEqual(told, ['engine', 'settings']);
});

test('the engine\'s update and its dismissal answer its facts; usage is sent only where the engine counts it', async () => {
  const { asked, fetch } = engine(() => Response.json({ release: '0.12.0', instance: 'i1', identityToken: 't', update: { version: '0.12.0', latest: '0.12.1', state: 'working' }, notices: [] }, { status: 202 }));
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER });
  assert.equal((await workspace.update.run()).update.state, 'working');
  await workspace.update.dismiss(5);
  workspace.usage.activity({ touched: true });
  const { usage: _usage, ...uncounted } = SERVER.features;
  createWorkspace({ origin: 'http://one.test', fetch, server: { ...SERVER, features: uncounted } }).usage?.activity({ touched: true });
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(asked.map(([method, path, body]) => [method, path, body]), [['POST', '/api/local/update', {}],
    ['POST', '/api/local/update', { dismiss: 5 }], ['POST', '/api/local/activity', { touched: true }]]);
});

test('a document is deleted by its id, guarded; a refusal is the service\'s words with its code; a computer says the file it is', async () => {
  const { asked, fetch } = engine((address, options) => {
    if (options.method !== 'DELETE') return Response.json({ id: ID, local: { path: '/real/place/bracket.step', project: null } });
    if (address.pathname.endsWith('/listed')) return Response.json({ id: 'listed', gone: true });
    if (address.pathname.endsWith('/unlisted')) return Response.json({ error: 'a.step is not a file the home lists: it is not deleted from here',
      hint: 'open it in the viewer first, or delete the file where it is', code: 'not_listed' }, { status: 403 });
    return Response.json({ error: '/work/a.step cannot be deleted: permission denied', hint: 'close the program that holds it', code: 'undeletable' }, { status: 403 });
  });
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER });
  assert.equal(await workspace.remove('listed'), undefined);
  await assert.rejects(workspace.remove('unlisted'), { code: 'not_listed', status: 403,
    message: 'a.step is not a file the home lists: it is not deleted from here; open it in the viewer first, or delete the file where it is' });
  await assert.rejects(workspace.remove('held'), { code: 'undeletable', status: 403, message: /cannot be deleted: permission denied; close the program/ });
  // What deleting it removes: the file where it really is, as the document's read says it.
  assert.equal(await workspace.computer.file(ID), '/real/place/bracket.step');
  assert.deepEqual(asked.map(([method, path, , guard]) => [method, path, guard]), [['DELETE', '/api/documents/listed', '1'],
    ['DELETE', '/api/documents/unlisted', '1'], ['DELETE', '/api/documents/held', '1'], ['GET', `/api/documents/${ID}`, null]]);
});

test('an account: who is signed in, its addresses, a document\'s share, signing out and the guide, each at the address the service said', async () => {
  const asked = [];
  let account = { id: 'a', email: 'me@example.com', name: 'Me' };
  const fetch = async (url, init = {}) => {
    const address = new URL(url);
    asked.push([init.method || 'GET', address.pathname, init.headers?.['x-cad-viewer'] ?? null, init.body ?? null]);
    if (address.pathname === '/v1/account') return account ? Response.json(account) : Response.json({ error: 'sign in' }, { status: 401 });
    if (address.pathname.endsWith('/share')) return Response.json({ id: 'x', shared: JSON.parse(init.body).shared, link: 'https://cad.example/p/x' });
    if (address.pathname === '/site/connect.json') return new Response('{"apps":[]}');
    return new Response(null, { status: 200 });
  };
  const { account: of } = createWorkspace({ origin: 'http://one.test', fetch, server: HOSTED });
  assert.deepEqual(await of.who(), { name: 'Me', email: 'me@example.com', manage: '/account' });
  account = { id: 'a', email: 'me@example.com', name: 'Me', username: 'me-too' };
  assert.deepEqual(await of.who(), { name: 'Me', email: 'me@example.com', username: 'me-too', manage: '/account' });
  account = { email: 'e', usage: { builder_seconds: 5, stored_bytes: 7 }, limits: { builder_seconds: 10, stored_bytes: 9 } };
  assert.deepEqual((await of.who()).usage, [{ id: 'time', used: 5, limit: 10 }, { id: 'storage', used: 7, limit: 9 }]);
  account = null;
  assert.equal(await of.who(), null, 'a visitor: signed in to no one');
  assert.deepEqual(await of.share('x', true), { link: 'https://cad.example/p/x', shared: true });
  assert.equal(await of.signOut(), '/signin', 'where the browser goes next');
  assert.equal(await of.guide(), '{"apps":[]}');
  assert.equal(of.signin('/p/x?view=pinned'), '/signin?next=%2Fp%2Fx%3Fview%3Dpinned');
  assert.equal(of.report('0e5a2c4e-9d7c-4a1e-8f0b-2b3c4d5e6f70', 'https://cad.example'),
    '/report?link=https%3A%2F%2Fcad.example%2Fp%2F0e5a2c4e-9d7c-4a1e-8f0b-2b3c4d5e6f70');
  assert.deepEqual(asked, [['GET', '/v1/account', null, null], ['GET', '/v1/account', null, null], ['GET', '/v1/account', null, null],
    ['GET', '/v1/account', null, null],
    ['POST', '/api/documents/x/share', '1', '{"shared":true}'], ['POST', '/signout', '1', ''], ['GET', '/site/connect.json', null, null]]);
  await assert.rejects(createWorkspace({ origin: 'http://one.test', server: HOSTED,
    fetch: async () => Response.json({ error: 'down', hint: 'try later' }, { status: 500 }) }).account.who(), /down; try later/);
  assert.equal(await createWorkspace({ origin: 'http://one.test', server: HOSTED, fetch: async () => new Response('', { status: 404 }) }).account.guide(), null);
});

test('a read its host holds already (a launch carried it) answers the first read of its place, the engine not asked', async () => {
  const { asked, fetch } = engine(() => Response.json({ place: 'recents', q: null, rows: [], recent: [], projects: [], truncated: false, revision: 'r2' }));
  const given = [{ place: 'recents', q: null, rows: [ROW], recent: [], projects: [], truncated: false, revision: 'r1' }];
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER, given });
  assert.equal((await workspace.home('recents')).revision, 'r1');
  assert.equal(asked.length, 0, 'the home draws with the launch');
  assert.equal((await workspace.home('recents')).revision, 'r2', 'taken once');
  assert.equal(asked.length, 1);
});

test('Send feedback posts the report with the guard header, and a report not taken says its status and when to try again', async () => {
  const sent = [];
  const answers = [
    { ok: true, status: 201, headers: new Headers(), json: async () => ({ id: '0b8f2c1e-6a4d-4c1b-9d7e-2f3a4b5c6d7e' }) },
    { ok: false, status: 429, headers: new Headers({ 'retry-after': '60' }), json: async () => ({ error: 'too many reports' }) },
    { ok: false, status: 502, headers: new Headers(), json: async () => ({ error: 'unreachable' }) },
    { ok: false, status: 503, headers: new Headers(), json: async () => { throw new SyntaxError('not JSON'); } },
  ];
  const fetch = async (url, options) => {
    if ((options?.method ?? 'GET') === 'GET') return Response.json({ source: 'viewer', version: '0.12.0', platform: 'darwin' });
    sent.push([url, options.method, options.headers['x-cad-viewer'], JSON.parse(options.body)]);
    const answer = answers.shift();
    if (!answer) throw new TypeError('Failed to fetch');
    return answer;
  };
  // Where the service names it (`features.feedback`).
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: { features: { feedback: {} } } });
  assert.deepEqual(await workspace.feedback.context(), { source: 'viewer', version: '0.12.0', platform: 'darwin' });
  const report = { kind: 'idea', message: 'Bolts, please.', include_context: false };
  assert.deepEqual(await workspace.feedback.send(report), { id: '0b8f2c1e-6a4d-4c1b-9d7e-2f3a4b5c6d7e' });
  assert.deepEqual(sent[0], ['http://one.test/api/feedback', 'POST', '1', report]);
  const refused = async () => workspace.feedback.send(report).then(() => assert.fail('taken'), (error) => [error.name, error.status, error.error, error.retryAfter]);
  assert.deepEqual(await refused(), ['CadFeedbackError', 429, 'too many reports', 60]);
  assert.deepEqual(await refused(), ['CadFeedbackError', 502, 'unreachable', undefined]);
  assert.deepEqual(await refused(), ['CadFeedbackError', 503, 'HTTP 503', undefined]);
  // No answer from the page's own service at all.
  assert.deepEqual(await refused(), ['CadFeedbackError', 0, 'unreachable', undefined]);
});
