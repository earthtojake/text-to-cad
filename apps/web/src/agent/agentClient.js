/**
 * The web viewer's client for the agent agent loop (`/api/v1/agent/*`).
 * Same-origin requests only; mutations carry the `x-cad-viewer` guard header
 * the engine requires on every changing request.
 */
const GUARD = { 'x-cad-viewer': '1' };

async function request(path, { method = 'GET', body } = {}) {
  const response = await fetch(path, {
    method,
    headers: { ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
               ...(method === 'GET' ? {} : GUARD) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  const text = await response.text();
  const data = text ? JSON.parse(text) : null;
  if (!response.ok) throw new Error(data?.error || `agent request failed (${response.status})`);
  return data;
}

export const listProjects = () => request('/api/v1/agent/projects').then(data => data.projects);
export const createProject = (name, files = []) => request('/api/v1/agent/projects', { method: 'POST', body: { name, files } });
export const updateProject = (id, change) => request(`/api/v1/agent/projects/${id}`, { method: 'PATCH', body: change });
export const deleteProject = id => request(`/api/v1/agent/projects/${id}`, { method: 'DELETE' });

export const listChats = projectId => request(`/api/v1/agent/projects/${projectId}/chats`).then(data => data.chats);
export const createChat = (projectId, title) => request(`/api/v1/agent/projects/${projectId}/chats`,
  { method: 'POST', body: title ? { title } : {} });
export const getChat = id => request(`/api/v1/agent/chats/${id}`);
export const deleteChat = id => request(`/api/v1/agent/chats/${id}`, { method: 'DELETE' });

export const runChat = (id, content, attachments) => request(`/api/v1/agent/chats/${id}/run`,
  { method: 'POST', body: attachments?.length ? { content, attachments } : { content } });

/** Stream a POST over SSE (`POST <path>`), calling `onEvent` per frame.
 *  Throws before any event when the request itself fails (non-ok / no body),
 *  so the caller can fall back to the JSON route; mid-stream failures surface
 *  as an `error` event from the server. */
async function streamPost(path, body, onEvent) {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...GUARD },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const text = await response.text().catch(() => '');
    let data = null;
    try { data = JSON.parse(text); } catch { /* non-JSON refusal */ }
    throw new Error(data?.error || `agent stream failed (${response.status})`);
  }
  if (!response.body) throw new Error('agent stream failed: no response body');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  const dispatch = (frame) => {
    let event = 'message';
    const dataLines = [];
    for (const line of frame.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim();
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim());
    }
    if (!dataLines.length) return;
    let data = null;
    try { data = JSON.parse(dataLines.join('\n')); } catch { return; }
    onEvent(event, data);
  };
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let index;
    while ((index = buffer.indexOf('\n\n')) >= 0) {
      dispatch(buffer.slice(0, index));
      buffer = buffer.slice(index + 2);
    }
  }
  if (buffer.trim()) dispatch(buffer);
}

/** Stream a run over SSE (`POST .../run/stream`). */
export function runChatStream(id, content, attachments, onEvent) {
  return streamPost(`/api/v1/agent/chats/${id}/run/stream`,
    attachments?.length ? { content, attachments } : { content }, onEvent);
}

/** Answer the chat's pending follow-up questions and resume the loop. */
export const answerChat = (id, answers) => request(`/api/v1/agent/chats/${id}/answer`,
  { method: 'POST', body: { answers } });

/** Stream a resume after answering (`POST .../answer/stream`). */
export function answerChatStream(id, answers, onEvent) {
  return streamPost(`/api/v1/agent/chats/${id}/answer/stream`, { answers }, onEvent);
}

export const getLlmConfig = () => request('/api/v1/agent/llm');
export const putLlmConfig = config => request('/api/v1/agent/llm', { method: 'PUT', body: config });
/** Ping the saved LLM config (a one-token request; nothing is stored). */
export const testLlmConfig = () => request('/api/v1/agent/llm/test', { method: 'POST' });

export const agentRoot = () => request('/api/v1/agent/root');
export const browseAgent = path => request(`/api/v1/agent/browse?path=${encodeURIComponent(path)}`);
