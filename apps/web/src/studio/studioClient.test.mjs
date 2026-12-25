import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as studio from './studioClient.js';

function stubFetch(capture) {
  globalThis.fetch = async (path, init) => {
    capture.push({ path, init });
    return { ok: true, text: async () => JSON.stringify({ projects: [], chats: [], documents: [], hasApiKey: false }) };
  };
}

test('listProjects reads the projects collection', async () => {
  const capture = [];
  stubFetch(capture);
  assert.deepEqual(await studio.listProjects(), []);
  assert.equal(capture[0].path, '/api/v1/studio/projects');
  assert.equal(capture[0].init.method, 'GET');
});

test('mutations carry the x-cad-viewer guard header', async () => {
  const capture = [];
  stubFetch(capture);
  await studio.createProject('Brackets', ['/tmp/a.step']);
  assert.equal(capture[0].init.method, 'POST');
  assert.equal(capture[0].init.headers['x-cad-viewer'], '1');
  assert.deepEqual(JSON.parse(capture[0].init.body), { name: 'Brackets', files: ['/tmp/a.step'] });
});

test('runChat posts the user message to the chat run route', async () => {
  const capture = [];
  stubFetch(capture);
  await studio.runChat('chat-1', 'What is here?');
  assert.equal(capture[0].path, '/api/v1/studio/chats/chat-1/run');
  assert.deepEqual(JSON.parse(capture[0].init.body), { content: 'What is here?' });
});

test('runChatStream parses SSE frames and sends the guard header', async () => {
  const capture = [];
  const encoder = new TextEncoder();
  globalThis.fetch = async (path, init) => {
    capture.push({ path, init });
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode('event: accepted\ndata: {"chatId":"chat-1"}\n\n'));
        controller.enqueue(encoder.encode('event: assistant\ndata: {"id":"m1","content":"hi"}\n\nevent: done\ndata: {"chat":{"id":"chat-1","messages":[]}}\n\n'));
        controller.close();
      },
    });
    return { ok: true, status: 200, body: stream, text: async () => '' };
  };
  const events = [];
  await studio.runChatStream('chat-1', 'Hello', undefined, (type, data) => events.push([type, data]));
  assert.equal(capture[0].path, '/api/v1/studio/chats/chat-1/run/stream');
  assert.equal(capture[0].init.headers['x-cad-viewer'], '1');
  assert.deepEqual(JSON.parse(capture[0].init.body), { content: 'Hello' });
  assert.deepEqual(events, [
    ['accepted', { chatId: 'chat-1' }],
    ['assistant', { id: 'm1', content: 'hi' }],
    ['done', { chat: { id: 'chat-1', messages: [] } }],
  ]);
});

test('runChat includes attachments in the body when present', async () => {
  const capture = [];
  stubFetch(capture);
  const attachments = [{ name: 'notes.txt', kind: 'text', text: 'hello' }];
  await studio.runChat('chat-1', 'Look', attachments);
  assert.deepEqual(JSON.parse(capture[0].init.body), { content: 'Look', attachments });
});

test('runChatStream throws on a non-ok response before any event', async () => {
  globalThis.fetch = async () => ({ ok: false, status: 409, text: async () => JSON.stringify({ error: 'LLM not configured' }) });
  await assert.rejects(() => studio.runChatStream('chat-1', 'Hello', undefined, () => {}), /LLM not configured/);
});

test('studioRoot and browseStudio read the server browse routes', async () => {
  const capture = [];
  stubFetch(capture);
  await studio.studioRoot();
  assert.equal(capture[0].path, '/api/v1/studio/root');
  await studio.browseStudio('sub dir');
  assert.equal(capture[1].path, '/api/v1/studio/browse?path=sub%20dir');
});

test('putLlmConfig sends the standard OpenAI-compatible fields only', async () => {
  const capture = [];
  stubFetch(capture);
  await studio.putLlmConfig({ baseURL: 'https://example.test/v1', model: 'example-model', apiKey: 'sk-EXAMPLE' });
  assert.deepEqual(JSON.parse(capture[0].init.body),
    { baseURL: 'https://example.test/v1', model: 'example-model', apiKey: 'sk-EXAMPLE' });
});

test('testLlmConfig posts to the llm test route with the viewer guard header', async () => {
  const capture = [];
  stubFetch(capture);
  await studio.testLlmConfig();
  assert.equal(capture[0].path, '/api/v1/studio/llm/test');
  assert.equal(capture[0].init.method, 'POST');
  assert.equal(capture[0].init.headers['x-cad-viewer'], '1');
});
