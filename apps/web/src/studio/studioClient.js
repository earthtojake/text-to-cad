/**
 * The web viewer's client for the studio agent loop (`/api/v1/studio/*`).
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
  if (!response.ok) throw new Error(data?.error || `studio request failed (${response.status})`);
  return data;
}

export const listProjects = () => request('/api/v1/studio/projects').then(data => data.projects);
export const createProject = (name, files = []) => request('/api/v1/studio/projects', { method: 'POST', body: { name, files } });
export const updateProject = (id, change) => request(`/api/v1/studio/projects/${id}`, { method: 'PATCH', body: change });
export const deleteProject = id => request(`/api/v1/studio/projects/${id}`, { method: 'DELETE' });

export const listChats = projectId => request(`/api/v1/studio/projects/${projectId}/chats`).then(data => data.chats);
export const createChat = (projectId, title) => request(`/api/v1/studio/projects/${projectId}/chats`,
  { method: 'POST', body: title ? { title } : {} });
export const getChat = id => request(`/api/v1/studio/chats/${id}`);
export const deleteChat = id => request(`/api/v1/studio/chats/${id}`, { method: 'DELETE' });

export const runChat = (id, content, attachments) => request(`/api/v1/studio/chats/${id}/run`,
  { method: 'POST', body: attachments?.length ? { content, attachments } : { content } });

/** Stream a run over SSE (`POST .../run/stream`), calling `onEvent` per frame.
 *  Throws before any event when the request itself fails (non-ok / no body), so
 *  the caller can fall back to `runChat`; mid-stream failures surface as an
 *  `error` event from the server. */
export async function runChatStream(id, content, attachments, onEvent) {
  const response = await fetch(`/api/v1/studio/chats/${id}/run/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...GUARD },
    body: JSON.stringify(attachments?.length ? { content, attachments } : { content }),
  });
  if (!response.ok) {
    const text = await response.text().catch(() => '');
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { /* non-JSON refusal */ }
    throw new Error(data?.error || `studio stream failed (${response.status})`);
  }
  if (!response.body) throw new Error('studio stream failed: no response body');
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

export const getLlmConfig = () => request('/api/v1/studio/llm');
export const putLlmConfig = config => request('/api/v1/studio/llm', { method: 'PUT', body: config });
/** Ping the saved LLM config (a one-token request; nothing is stored). */
export const testLlmConfig = () => request('/api/v1/studio/llm/test', { method: 'POST' });

export const studioRoot = () => request('/api/v1/studio/root');
export const browseStudio = path => request(`/api/v1/studio/browse?path=${encodeURIComponent(path)}`);
