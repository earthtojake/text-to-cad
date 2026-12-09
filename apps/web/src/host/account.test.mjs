import assert from 'node:assert/strict';
import test from 'node:test';
import { accountChanges, readAccount, readGuideText, reportFor, signinFor, signinOnRefusal, signOut } from './account.js';

const ORIGIN = 'https://cad.example';
const answer = (status, body = {}) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

test('a read of the home or of a document refused 401 sends the browser to sign in and back, once; nothing else does', async () => {
  const gone = [];
  let status = 401;
  const fetch = signinOnRefusal(async () => answer(status), { go: href => gone.push(href), where: () => '/p/x?view=pinned', origin: ORIGIN });
  for (const url of ['/api/settings', '/api/documents/x/file?name=a.step', '/v1/account', '/api/server']) await fetch(url);
  await fetch('/api/home', { method: 'POST' });
  assert.deepEqual(gone, [], 'a visitor\'s refused settings, a file, the account and a change are the caller\'s');
  const refused = await fetch('/api/documents/x');
  assert.equal(refused.status, 401, 'the answer is still the caller\'s');
  await fetch('/api/home?place=recents');
  assert.deepEqual(gone, [`${ORIGIN}/signin?next=%2Fp%2Fx%3Fview%3Dpinned`]);
  status = 200;
  assert.equal((await fetch('/api/home')).status, 200);
  // From the home, the home's own address again: the service shows a browser signed in to no one its front page.
  const left = [];
  status = 401;
  await signinOnRefusal(async () => answer(status), { go: href => left.push(href), where: () => '/home?place=recents', origin: ORIGIN })('/api/home?place=recents');
  assert.deepEqual(left, ['/home']);
  assert.equal(signinFor('/home', ORIGIN), `${ORIGIN}/signin?next=%2Fhome`);
});

test('the account: its name, email and page; none for a visitor; its usage only where the service says it', async () => {
  const asked = [];
  const read = await readAccount({ fetch: async (url, init) => { asked.push([url, init.credentials]); return answer(200, { id: 'a', email: 'me@example.com', name: 'Me' }); } });
  assert.deepEqual(read, { name: 'Me', email: 'me@example.com', manage: '/account' });
  assert.deepEqual(asked, [['/v1/account', 'same-origin']]);
  assert.equal(await readAccount({ fetch: async () => answer(401) }), null);
  const counted = await readAccount({ fetch: async () => answer(200, { email: 'e', usage: { builder_seconds: 5, stored_bytes: 7 }, limits: { builder_seconds: 10, stored_bytes: 9 } }) });
  assert.deepEqual(counted.usage, [{ id: 'time', used: 5, limit: 10 }, { id: 'storage', used: 7, limit: 9 }]);
  await assert.rejects(readAccount({ fetch: async () => answer(500, { error: 'down', hint: 'try later' }) }), /500 .*try later/);
});

test('a share, its end and a deletion are changes of this origin with the change header; signing out posts and goes to sign in', async () => {
  const asked = [];
  const fetch = async (url, init) => {
    asked.push([url, init.method, init.headers['x-cad-viewer'], init.body ?? null, init.credentials]);
    return url.endsWith('/share') ? answer(200, { id: 'x', shared: JSON.parse(init.body).shared, link: `${ORIGIN}/p/x` }) : new Response(null, { status: 204 });
  };
  const changes = accountChanges({ fetch });
  assert.deepEqual(await changes.share('x', true), { link: `${ORIGIN}/p/x`, shared: true });
  await changes.remove('x');
  let went = null;
  await signOut({ fetch: async (url, init) => { asked.push([url, init.method, init.headers['x-cad-viewer'], init.referrerPolicy, init.credentials]); return new Response(null, { status: 200 }); }, go: href => { went = href; } });
  assert.deepEqual(asked, [
    ['/api/documents/x/share', 'POST', '1', '{"shared":true}', 'same-origin'],
    ['/api/documents/x', 'DELETE', '1', null, 'same-origin'],
    ['/signout', 'POST', '1', 'same-origin', 'same-origin'],
  ]);
  assert.equal(went, '/signin');
  await assert.rejects(accountChanges({ fetch: async () => answer(404, { error: 'not_found', hint: 'no document x is here' }) }).remove('x'), /404 .*no document x/);
});

test('the guide to connecting an agent is the static site\'s; none where it keeps none', async () => {
  assert.equal(await readGuideText({ fetch: async url => (url === '/site/connect.json' ? new Response('{"apps":[]}') : answer(404)) }), '{"apps":[]}');
  assert.equal(await readGuideText({ fetch: async () => new Response('', { status: 404 }) }), null);
});

test('a document is reported by the service\'s form, its page\'s link filled in', () => {
  assert.equal(reportFor('0e5a2c4e-9d7c-4a1e-8f0b-2b3c4d5e6f70', ORIGIN),
    '/report?link=https%3A%2F%2Fcad.example%2Fp%2F0e5a2c4e-9d7c-4a1e-8f0b-2b3c4d5e6f70');
});
