import assert from 'node:assert/strict';
import test from 'node:test';
import { hereAddress, signinOnRefusal } from './account.js';

const answer = (status, body = {}) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
// The workspace's account, as a service whose documents are one's says its addresses.
const ACCOUNT = { home: '/home', signin: next => `/signin?${new URLSearchParams({ next })}` };

test('a read of the home or of a document refused 401 sends the browser to sign in and back, once; nothing else does', async () => {
  const gone = [];
  let status = 401;
  const fetch = signinOnRefusal(async () => answer(status), { account: async () => ACCOUNT, go: href => gone.push(href), where: () => '/p/x?view=pinned' });
  for (const url of ['/api/settings', '/api/documents/x/file?name=a.step', '/v1/account', '/api/server']) await fetch(url);
  await fetch('/api/home', { method: 'POST' });
  assert.deepEqual(gone, [], 'a visitor\'s refused settings, a file, the account and a change are the caller\'s');
  const refused = await fetch('/api/documents/x');
  assert.equal(refused.status, 401, 'the answer is still the caller\'s');
  await fetch('/api/home?place=recents');
  assert.deepEqual(gone, ['/signin?next=%2Fp%2Fx%3Fview%3Dpinned']);
  status = 200;
  assert.equal((await fetch('/api/home')).status, 200);
  // From the home, the home's own address again: the service shows a browser signed in to no one its front page.
  const left = [];
  status = 401;
  await signinOnRefusal(async () => answer(status), { account: () => ACCOUNT, go: href => left.push(href), where: () => '/home?place=recents' })('/api/home?place=recents');
  assert.deepEqual(left, ['/home']);
});

test('where the documents are no account\'s, or the service never said what it is, a refused read is the caller\'s alone', async () => {
  const gone = [];
  const options = { go: href => gone.push(href), where: () => '/p/x' };
  assert.equal((await signinOnRefusal(async () => answer(401), { ...options, account: () => null })('/api/documents/x')).status, 401);
  assert.equal((await signinOnRefusal(async () => answer(401), { ...options, account: async () => { throw new Error('unread'); } })('/api/home')).status, 401);
  assert.equal((await signinOnRefusal(async () => answer(401), options)('/api/home')).status, 401);
  assert.deepEqual(gone, []);
});

test('the address sign-in comes back to is the page\'s path and query, never its hash', () => {
  assert.equal(hereAddress({ pathname: '/p/x', search: '?view=pinned', hash: '#a' }), '/p/x?view=pinned');
});
