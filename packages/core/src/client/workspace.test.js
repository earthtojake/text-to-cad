// A local engine's workspace: the home read a place at a time with one row, its changes by `POST /api/home`, the
// projects, this computer's actions, the settings and the engine -- each at its `/api` route -- and what changes,
// heard on the host's events port and never asked on a timer: a place is told only when its revision is another than
// its last read's. Against a stand-in engine (a fetch) and a stand-in events port.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createWorkspace, LEAST_PLACE } from './workspace.js';

const ID = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
const ROW = { id: ID, kind: 'step', name: 'bracket.step', path: 'C:/work/bracket.step', project: { id: 'p1', path: 'bracket.step' },
  folder: false, gone: false, version: 'v1', size: 10, updated: 5, opened: 6, starred: false, picture: '77', parts: 3 };
const SERVER = { app: 'cad-viewer', instance: 'i1', identityToken: 't1', release: '0.12.0', update: null, notices: [], platform: 'win32',
  home: 'C:/Users/me', start: 'C:/work', capabilities: { pick: true, pickAny: false, reveal: true, link: true, openInBrowser: false, activity: true },
  kinds: { reads: ['step'], exports: {} } };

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

test('what the engine does for who asks is the data it said, false for what it did not say', () => {
  const workspace = createWorkspace({ server: SERVER, fetch: async () => { throw new Error('nothing is asked'); } });
  assert.deepEqual({ ...workspace.capabilities }, SERVER.capabilities);
  assert.equal(workspace.server.platform, 'win32');
  assert.deepEqual({ ...createWorkspace({ server: { capabilities: { pickAny: true } } }).capabilities },
    { pick: false, pickAny: false, reveal: false, link: false, openInBrowser: false, activity: false }, 'no chooser: no chooser of either');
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
  assert.deepEqual(asked.map(([method, path]) => [method, path]), [['GET', '/api/home?place=project%2Fp1'], ['GET', '/api/home?place=recents&q=arm++bracket']]);
});

test('each change is POST /api/home by the document\'s id, guarded, and answers its row; a picture and a count name the version read', async () => {
  const { asked, fetch } = engine(() => Response.json({ row: { ...ROW, starred: true } }));
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER });
  assert.equal((await workspace.star(ID, true)).starred, true);
  await workspace.star(ID, false);
  await workspace.opened(ID);
  await workspace.remove(ID);
  await workspace.keepPicture(ID, new Blob([new Uint8Array([1, 2, 3])]), 'v1');
  await workspace.count(ID, 12, 'v1');
  assert.deepEqual(asked.map(([method, path, body, guard]) => [method, path, body, guard]), [
    ['POST', '/api/home', { action: 'star', id: ID }, '1'], ['POST', '/api/home', { action: 'unstar', id: ID }, '1'],
    ['POST', '/api/home', { action: 'opened', id: ID }, '1'], ['POST', '/api/home', { action: 'remove', id: ID }, '1'],
    ['POST', '/api/home', { action: 'picture', id: ID, png: 'AQID', version: 'v1' }, '1'],
    ['POST', '/api/home', { action: 'count', id: ID, parts: 12, version: 'v1' }, '1']]);
});

test('the projects, the chooser, Reveal, Open in and the link are the engine\'s /api routes', async () => {
  const { asked, fetch } = engine((address, options) => {
    if (address.pathname === '/api/projects') return Response.json({ project: { id: 'p1', name: 'work', root: 'C:/work' }, made: true }, { status: 201 });
    if (address.pathname.startsWith('/api/projects/')) return Response.json({ projects: [] });
    if (address.pathname === '/api/local/pick') return Response.json(JSON.parse(options.body).any ? { path: 'C:/work', folder: true } : { path: 'C:/work/a.step' });
    if (address.pathname === '/api/local/open-in') return Response.json({ targets: [] });
    if (address.pathname === '/api/local/link') return Response.json({ link: '9.abc', expires: 9 });
    if (address.pathname === '/api/local/open') return Response.json({ error: 'no such app', hint: 'install it' }, { status: 400 });
    return new Response(null, { status: 204 });
  });
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER });
  assert.deepEqual(await workspace.projects.add('C:/work'), { project: { id: 'p1', name: 'work', root: 'C:/work', created: null, opened: null, missing: false }, made: true });
  assert.deepEqual(await workspace.projects.remove('p1'), []);
  assert.equal(await workspace.pick('file'), 'C:/work/a.step');
  assert.equal(await workspace.pick('folder', { start: 'C:/' }), 'C:/work/a.step');
  assert.deepEqual(await workspace.pick('any'), { path: 'C:/work', folder: true });
  await workspace.reveal('C:/work/a.step');
  assert.deepEqual(await workspace.openIn.apps(ID), { targets: [] });
  await assert.rejects(workspace.openIn.open(ID, 'source', 'x'), /no such app; install it/);
  assert.deepEqual(await workspace.link(), { link: '9.abc', expires: 9 });
  assert.deepEqual(asked.map(([method, path, body]) => [method, path, body]), [
    ['POST', '/api/projects', { path: 'C:/work' }], ['DELETE', '/api/projects/p1', null],
    ['POST', '/api/local/pick', {}], ['POST', '/api/local/pick', { folder: true, start: 'C:/' }], ['POST', '/api/local/pick', { any: true }],
    ['POST', '/api/local/reveal', { path: 'C:/work/a.step' }], ['GET', `/api/local/open-in?id=${ID}`, null],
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

test('the settings are one read shared until they change: a change made here, or the settings event', async () => {
  let locale = 'de';
  const { asked, fetch } = engine((address, options) => {
    if (options.method === 'PUT') locale = JSON.parse(options.body).language.locale;
    return Response.json({ language: { locale }, telemetry: null, whats_new: { seen: ['0.11'], release: '0.12.0' }, notices: { dismissed: ['a'] } });
  });
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER, events });
  const [first, second] = await Promise.all([workspace.settings.read(), workspace.settings.read()]);
  assert.equal(first, second);
  assert.deepEqual(first.notices.dismissed, ['a']);
  assert.equal((await workspace.settings.write({ language: { locale: 'fr' } })).language.locale, 'fr');
  assert.equal((await workspace.settings.read()).language.locale, 'fr', 'the change answered is what is read');
  const changes = [];
  workspace.watch({}, change => changes.push(change));
  events.say('settings', { language: { locale: 'it' }, telemetry: null, whats_new: null, notices: { dismissed: [] } });
  assert.equal((await workspace.settings.read()).language.locale, 'it', 'another page\'s change, heard');
  assert.deepEqual(changes.map(change => change.type), ['settings']);
  assert.deepEqual(asked.map(([method, path]) => [method, path]), [['GET', '/api/settings'], ['PUT', '/api/settings']]);
});

test('a watch tells a place only when its revision is another than its last read\'s, and the engine as it changes', async () => {
  let revision = 'r1';
  const { asked, fetch } = engine(() => Response.json({ place: 'recents', q: null, rows: [], recent: [], projects: [], truncated: false, revision }));
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER, events });
  const changes = [];
  const stop = workspace.watch({ places: ['recents'] }, change => changes.push(change));
  assert.deepEqual([...events.subscriptions][0].watched, { places: ['recents'] });
  await workspace.home('recents');
  events.say('home', { place: 'recents', revision: 'r1' });
  assert.deepEqual(changes, [], 'the revision the read answered is no news');
  events.say('home', { place: 'starred', revision: 'x' });
  assert.deepEqual(changes, [], 'a place it does not watch');
  events.say('home', { place: 'recents', revision: 'r2' });
  assert.deepEqual(changes, [{ type: 'home', place: 'recents', revision: 'r2' }]);
  // Heard while a read is under way: compared with what that read answers.
  revision = 'r3';
  const reading = workspace.home('recents');
  events.say('home', { place: 'recents', revision: 'r4' });
  assert.equal(changes.length, 1, 'not told while the read is out');
  await reading;
  assert.deepEqual(changes.at(-1), { type: 'home', place: 'recents', revision: 'r4' }, 'the read answered an older one');
  events.say('engine', { instance: 'i2', identityToken: 't2', release: '0.12.1', update: null, notices: [] });
  assert.equal(changes.at(-1).type, 'engine');
  assert.equal(workspace.server.instance, 'i2', 'the engine\'s facts are kept as they are said');
  events.say('refused', { kind: 'place', name: 'recents', error: 'no such place' });
  assert.deepEqual(changes.at(-1), { type: 'refused', place: 'recents', error: 'no such place' });
  stop();
  assert.equal(events.subscriptions.size, 0);
  assert.equal(asked.length, 2, 'nothing is asked but the reads asked for');
});

test('a watch that names no place names the cheapest, so the engine and the settings still come', () => {
  const events = port();
  createWorkspace({ server: SERVER, events }).watch({}, () => {});
  assert.deepEqual([...events.subscriptions][0].watched, { places: [LEAST_PLACE] });
});

test('the engine\'s update and its dismissal answer its facts; usage is sent only where the engine counts it', async () => {
  const { asked, fetch } = engine(() => Response.json({ release: '0.12.0', instance: 'i1', cadUpdate: { version: '0.12.0', latest: '0.12.1', state: 'working' }, cadNotices: [] }, { status: 202 }));
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, server: SERVER });
  assert.equal((await workspace.engine.update()).update.state, 'working');
  await workspace.engine.dismissUpdate(5);
  workspace.activity({ touched: true });
  createWorkspace({ origin: 'http://one.test', fetch, server: { ...SERVER, capabilities: { ...SERVER.capabilities, activity: false } } }).activity({ touched: true });
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(asked.map(([method, path, body]) => [method, path, body]), [['POST', '/api/local/update', {}],
    ['POST', '/api/local/update', { dismiss: 5 }], ['POST', '/api/local/activity', { touched: true }]]);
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
