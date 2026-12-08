import assert from "node:assert/strict";
import test from "node:test";
import { readPartLink, createPartLinkCommands, listenForPartLinks } from "./partLinks.js";

const ID = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab";
const OTHER = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ac";
test("a part link uses a document id and a percent-encoded canonical selector", () => {
  const selector = 'assembly/"M3/M4 screw".2';
  assert.deepEqual(readPartLink('/' + ID, '#select=' + encodeURIComponent(selector)), { documentId: ID, selector });
  assert.equal(readPartLink('/', '#select=part'), null);
  assert.equal(readPartLink('/' + ID, '#other=part'), null);
  assert.equal(readPartLink('/' + ID, '#select=%XX'), null);
  assert.equal(readPartLink('/' + ID, '#select=%00'), null);
  assert.equal(readPartLink('/' + ID, '#select='), null);
});
test("a stale acknowledgement or navigation cannot apply a selection to another document", () => {
  const errors = [];
  const commands = createPartLinkCommands(error => errors.push(error));
  commands.request({ documentId: ID, selector: 'first' });
  const first = commands.getSnapshot().selectReference.key;
  commands.request({ documentId: ID, selector: 'second' });
  commands.acknowledge('selectReference', first, 'stale');
  assert.equal(commands.getSnapshot().selectReference.selector, 'second');
  commands.discardExcept(ID);
  assert.equal(commands.getSnapshot().selectReference.selector, 'second');
  commands.discardExcept(OTHER);
  assert.deepEqual(commands.getSnapshot(), {});
  assert.deepEqual(errors, [null, null]);
});
test("a link selects locally, preserves the private query, and delivers to matching pages only", () => {
  const channels = new Set();
  class Channel extends EventTarget {
    constructor() { super(); channels.add(this); }
    postMessage(data) { for (const other of channels) if (other !== this) other.dispatchEvent(new MessageEvent('message', { data })); }
    close() { channels.delete(this); }
  }
  function page(id, hash = '') {
    const p = new EventTarget();
    p.location = { pathname: '/' + id, search: '?token=private', hash };
    p.history = { state: null, replaceState(_state, _title, url) {
      assert.equal(url, '/' + id + '?token=private');
      p.location.hash = '';
    } };
    p.BroadcastChannel = Channel;
    return p;
  }
  const a = createPartLinkCommands(() => {});
  const b = createPartLinkCommands(() => {});
  const c = createPartLinkCommands(() => {});
  const stopA = listenForPartLinks(a, page(ID));
  const stopC = listenForPartLinks(c, page(OTHER));
  const p = page(ID, '#select=lower%20cover');
  const stopB = listenForPartLinks(b, p);
  try {
    assert.equal(a.getSnapshot().selectReference.selector, 'lower cover');
    assert.equal(b.getSnapshot().selectReference.selector, 'lower cover');
    assert.deepEqual(c.getSnapshot(), {});
    assert.equal(p.location.hash, '');
    assert.equal(p.location.search, '?token=private');
    p.location.hash = '#select=lower%20cover';
    const previous = a.getSnapshot().selectReference.key;
    p.dispatchEvent(new Event('hashchange'));
    assert.notEqual(a.getSnapshot().selectReference.key, previous);
  } finally { stopA(); stopB(); stopC(); }
});
