import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { AgentChatWindow, convertImageToJpeg } from '../../dist/agent/AgentChatWindow.js';
import { deriveProjectModels } from '../../dist/agent/chatThread.js';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const project = { id: 'project-1', name: 'P', files: [] };
const chat = { id: 'chat-1', title: 'Chat', messages: [] };
const nowSec = Math.floor(Date.now() / 1000);

function source(runChat, messages = [], runChatStream, listChatsPayload, answerChatStream) {
  return {
    listProjects: vi.fn(async () => [project]),
    createProject: vi.fn(),
    listChats: vi.fn(async () => listChatsPayload ?? [{ id: chat.id, title: chat.title, messages }]),
    createChat: vi.fn(async () => ({ ...chat, id: 'chat-2', title: 'New chat', messages: [] })),
    getChat: vi.fn(async (id) => (listChatsPayload ?? []).find(candidate => candidate.id === id) ?? { ...chat, messages }),
    runChat,
    ...(runChatStream ? { runChatStream } : {}),
    ...(answerChatStream ? { answerChatStream, answerChat: vi.fn() } : {}),
    llm: { load: vi.fn(async () => ({ baseURL: 'http://llm.test/v1', model: 'm', hasApiKey: true })) },
  };
}

const renderWindow = (src, extra = {}) => render(<AgentChatWindow source={src} project={project} onOpenDocument={vi.fn()} {...extra} />);
const openChat = async (user) => { await user.click(await screen.findByRole('button', { name: /Chat/ })); };

it('home list is visible on entry, fades after clicking away, and restores on hover; the window root is borderless', async () => {
  const user = userEvent.setup();
  renderWindow(source(vi.fn()));
  const win = await screen.findByLabelText('Agent');
  expect(win.className).not.toContain('border');
  expect(win.className).not.toContain('rounded-xl');
  expect(win.className).not.toContain('shadow-lg');
  expect(win.className).toContain('bottom-4');
  // Entering a project defaults to the chat home screen (chat list), not a chat view.
  expect(screen.queryByRole('button', { name: 'Back to chats' })).toBeNull();
  await screen.findByRole('button', { name: /Chat/ });
  const homeList = document.querySelector('[data-agent-home-list]');
  expect(homeList.className).toContain('opacity-100');
  await user.hover(homeList);
  await waitFor(() => expect(document.querySelector('[data-agent-home-list]').className).toContain('opacity-100'));
  await user.unhover(homeList);
  await waitFor(() => expect(document.querySelector('[data-agent-home-list]').className).toContain('opacity-0'));
  await waitFor(() => expect(document.querySelector('[data-agent-home-list]').className).toContain('pointer-events-none'));
});

it('chat view has no header: the back button is in the prompt row, the placeholder is "Describe a change or new asset you want to create", and the send button is in flow', async () => {
  const user = userEvent.setup({ skipHover: true });
  renderWindow(source(vi.fn(), [{ id: 'm1', role: 'user', content: 'hello', created: nowSec }]));
  await openChat(user);
  expect(document.querySelector('[data-agent-chat-header]')).toBeNull();
  const back = await screen.findByRole('button', { name: 'Back to chats' });
  const row = document.querySelector('[data-agent-prompt-row]');
  expect(row.contains(back)).toBe(true);
  expect(await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' })).toBeTruthy();
  const send = screen.getByRole('button', { name: 'Send' });
  expect(send.className).not.toContain('absolute');
  expect(row.contains(send)).toBe(true);
  // No opacity-0 ancestor between the back button and the window root: the
  // prompt row stays visible while the log fades.
  let ancestor = back.parentElement;
  while (ancestor && !ancestor.hasAttribute('data-agent-chat')) {
    expect(ancestor.className).not.toContain('opacity-0');
    ancestor = ancestor.parentElement;
  }
});

it('thread fades when unfocused and focusing the prompt box reveals it again', async () => {
  const user = userEvent.setup({ skipHover: true });
  renderWindow(source(vi.fn(), [{ id: 'm1', role: 'user', content: 'hello', created: nowSec }]));
  await openChat(user);
  const log = document.querySelector('[data-agent-chat-log]')!;
  await user.hover(log);
  await user.unhover(log);
  // The chat-row click left focus inside the window, so mouse-leave alone
  // keeps the thread visible; moving focus out of the window dismisses it.
  expect(document.querySelector('[data-agent-thread-fade]').className).toContain('opacity-100');
  const composer = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' });
  fireEvent.focus(composer);
  fireEvent.blur(composer, { relatedTarget: document.body });
  await waitFor(() => expect(document.querySelector('[data-agent-thread-fade]').className).toContain('opacity-0'));
  await user.click(composer);
  await waitFor(() => expect(document.querySelector('[data-agent-thread-fade]').className).toContain('opacity-100'));
});

it('home lists chats most-recent-first with dates and a back button returns to home', async () => {
  const user = userEvent.setup({ skipHover: true });
  const older = { id: 'chat-old', title: 'Older', created: nowSec - 3600 * 5, messages: [{ id: 'o1', role: 'user', content: 'old', created: nowSec - 3600 * 5 }] };
  const newer = { id: 'chat-new', title: 'Newer', created: nowSec - 120, messages: [{ id: 'n1', role: 'user', content: 'new', created: nowSec - 120 }] };
  renderWindow(source(vi.fn(), [], undefined, [older, newer]));
  const rows = await screen.findAllByRole('button', { name: /Older|Newer/ });
  expect(rows[0].getAttribute('data-agent-chat-row')).toBe('chat-new');
  expect(rows[1].getAttribute('data-agent-chat-row')).toBe('chat-old');
  expect(rows[0].textContent).toContain('2m ago');
  await user.click(rows[0]);
  expect(await screen.findByRole('button', { name: 'Back to chats' })).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Back to chats' }));
  expect(await screen.findByRole('button', { name: /Newer/ })).toBeTruthy();
});

it('submitting the home prompt creates a chat and sends in it', async () => {
  const user = userEvent.setup({ skipHover: true });
  const runChat = vi.fn(async () => ({ ...chat, id: 'chat-2', messages: [{ id: 'm1', role: 'assistant', content: 'done' }] }));
  const src = source(runChat);
  renderWindow(src);
  const composer = await screen.findByRole('textbox', { name: "Describe a change or new asset you want to create" });
  await user.type(composer, 'Build a bracket');
  await user.click(screen.getByRole('button', { name: 'Send' }));
  await waitFor(() => expect(src.createChat).toHaveBeenCalledWith(project.id));
  await waitFor(() => expect(runChat).toHaveBeenCalledWith('chat-2', 'Build a bracket'));
});

it('renders a tool error collapsed by name only, expand shows the full JSON', async () => {
  const user = userEvent.setup({ skipHover: true });
  const stderr = Array.from({ length: 8 }, (_, i) => `stderr line ${i + 1}`).join('\n');
  renderWindow(source(vi.fn(), [{ id: 'm1', role: 'tool', content: JSON.stringify({ error: 'cad run failed (exit 1)', path: '/tmp/bracket.py', stderr }), toolCallId: 'c1', toolName: 'run_model' }]));
  await openChat(user);
  const row = await screen.findByRole('button', { name: /run_model/ });
  expect(row.getAttribute('aria-expanded')).toBe('false');
  expect(document.body.textContent).not.toContain('stderr line 1');
  await user.click(row);
  expect(row.getAttribute('aria-expanded')).toBe('true');
  expect(screen.getByLabelText('Tool details').textContent).toContain('stderr line 7');
});

it('shows a pending user bubble and working state while streaming, appends incrementally and loads the built document', async () => {
  const user = userEvent.setup({ skipHover: true });
  let emit; let release;
  const runChatStream = vi.fn((_id, _content, onEvent) => { emit = onEvent; return new Promise(resolve => { release = resolve; }); });
  const onOpenDocument = vi.fn();
  renderWindow(source(vi.fn(), [], runChatStream), { onOpenDocument });
  await openChat(user);
  const composer = await screen.findByRole('textbox', { name: "Describe a change or new asset you want to create" });
  await user.type(composer, 'Build a bracket');
  await user.click(screen.getByRole('button', { name: 'Send' }));
  expect(await screen.findByText('Sending…')).toBeTruthy();
  expect(screen.getByText('Working…')).toBeTruthy();
  expect(document.querySelector('[data-pending="pending"]')?.textContent).toContain('Build a bracket');
  emit('accepted', { chatId: chat.id });
  await waitFor(() => expect(document.querySelector('[data-pending="accepted"]')).toBeTruthy());
  emit('tool_call', { id: 'c1', name: 'run_model' });
  expect(await screen.findByRole('button', { name: /run_model/ })).toBeTruthy();
  emit('tool_result', { id: 'c1', name: 'run_model', result: { id: 'doc-1', name: 'bracket' } });
  expect(onOpenDocument).toHaveBeenCalledWith('doc-1');
  emit('assistant', { id: 'm2', content: 'Built it.' });
  expect(await screen.findByText('Built it.')).toBeTruthy();
  emit('done', { chat: { ...chat, messages: [
    { id: 'u1', role: 'user', content: 'Build a bracket' },
    { id: 'm2', role: 'assistant', content: 'Built it.' },
  ] } });
  release();
  await waitFor(() => expect(composer.value).toBe(''));
  expect(document.querySelector('[data-pending]')).not.toBeTruthy();
});

it('preserves the draft when runChat rejects and clears it on success', async () => {
  const user = userEvent.setup({ skipHover: true });
  const runChat = vi.fn()
    .mockRejectedValueOnce(new Error('the API key was rejected'))
    .mockResolvedValueOnce({ ...chat, messages: [{ id: 'm1', role: 'assistant', content: 'done' }] });
  renderWindow(source(runChat));
  await openChat(user);
  const composer = await screen.findByRole('textbox', { name: "Describe a change or new asset you want to create" });
  await user.type(composer, 'Build a bracket');
  await user.click(screen.getByRole('button', { name: 'Send' }));
  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('API key was rejected'));
  expect(composer.value).toBe('Build a bracket');
  await user.click(screen.getByRole('button', { name: 'Send' }));
  await waitFor(() => expect(composer.value).toBe(''));
  expect(runChat).toHaveBeenCalledTimes(2);
});

it('scrolls the thread to the bottom on open and when a message arrives', async () => {
  const user = userEvent.setup({ skipHover: true });
  const scrollTo = vi.fn();
  Object.defineProperty(Element.prototype, 'scrollTo', { configurable: true, value: scrollTo });
  const descriptor = Object.getOwnPropertyDescriptor(Element.prototype, 'scrollHeight');
  Object.defineProperty(Element.prototype, 'scrollHeight', { configurable: true, get() { return 999; } });
  try {
    let emit;
    const runChatStream = vi.fn((_id, _content, onEvent) => { emit = onEvent; return new Promise(() => {}); });
    renderWindow(source(vi.fn(), [], runChatStream));
    await openChat(user);
    await waitFor(() => expect(scrollTo).toHaveBeenCalledWith({ top: 999, behavior: 'auto' }));
    const composer = await screen.findByRole('textbox', { name: "Describe a change or new asset you want to create" });
    await user.type(composer, 'Build a bracket');
    await user.click(screen.getByRole('button', { name: 'Send' }));
    expect(await screen.findByText('Sending…')).toBeTruthy();
    scrollTo.mockClear();
    emit('assistant', { id: 'm2', content: 'Built it.' });
    await waitFor(() => expect(scrollTo).toHaveBeenCalledWith({ top: 999, behavior: 'smooth' }));
  } finally {
    if (descriptor) Object.defineProperty(Element.prototype, 'scrollHeight', descriptor);
    else delete Element.prototype.scrollHeight;
    delete Element.prototype.scrollTo;
  }
});

it('Enter submits and Shift+Enter inserts a newline without submitting', async () => {
  const user = userEvent.setup({ skipHover: true });
  const runChat = vi.fn(async () => ({ ...chat, messages: [{ id: 'm1', role: 'assistant', content: 'done' }] }));
  renderWindow(source(runChat));
  await openChat(user);
  const composer = await screen.findByRole('textbox', { name: "Describe a change or new asset you want to create" });
  await user.type(composer, 'Build a bracket');
  await user.keyboard('{Enter}');
  await waitFor(() => expect(runChat).toHaveBeenCalledTimes(1));
  expect(runChat).toHaveBeenCalledWith(chat.id, 'Build a bracket');
  await user.type(composer, 'line one');
  await user.keyboard('{Shift>}{Enter}{/Shift}');
  expect(composer.value).toBe('line one\n');
  expect(runChat).toHaveBeenCalledTimes(1);
});

it('composer auto-grows with content and caps at eight rows', async () => {
  const user = userEvent.setup({ skipHover: true });
  renderWindow(source(vi.fn()));
  const composer = await screen.findByRole('textbox', { name: "Describe a change or new asset you want to create" });
  Object.defineProperty(composer, 'scrollHeight', {
    configurable: true, get() { return this.value.length * 10 + 24; },
  });
  await user.type(composer, 'ab');
  await waitFor(() => expect(composer.style.height).toBe('44px'));
  await user.type(composer, 'c'.repeat(30));
  await waitFor(() => expect(composer.style.height).toBe('192px'));
});

it('derives models from a listChats-shaped payload with a run_model result', () => {
  const payload = [{ id: 'c1', title: 'Build', created: nowSec - 60, messages: [
    { id: 'u1', role: 'user', content: 'make it', created: nowSec - 60 },
    { id: 'm1', role: 'tool', content: JSON.stringify({ id: 'bent_bracket', name: 'bent_bracket.py' }), toolCallId: 'c1', toolName: 'run_model', created: nowSec - 30 },
  ] }];
  expect(deriveProjectModels(payload)).toEqual([{ id: 'bent_bracket', name: 'bent_bracket.py' }]);
});

it('lists project models from tool_result ids, deduped and most-recent first', () => {
  const chats = [
    { id: 'c2', messages: [
      { id: 'm1', role: 'tool', content: JSON.stringify({ id: 'doc-2', name: 'second.py' }), toolName: 'run_model' },
      { id: 'm2', role: 'tool', content: JSON.stringify({ id: 'doc-1', name: 'first.py' }), toolName: 'run_model' },
      { id: 'm3', role: 'tool', content: JSON.stringify({ id: 'doc-2', name: 'second.py' }), toolName: 'run_model' },
    ] },
    { id: 'c1', messages: [{ id: 'm0', role: 'tool', content: JSON.stringify({ id: 'doc-1' }), toolName: 'run_model' }] },
  ];
  expect(deriveProjectModels(chats, id => id === 'doc-1' ? 'First model' : undefined))
    .toEqual([{ id: 'doc-2', name: 'second.py' }, { id: 'doc-1', name: 'First model' }]);
});

it('auto-loads the most recent model, keeps the panel closed by default, and opens on Show models', async () => {
  const user = userEvent.setup({ skipHover: true });
  const onOpenDocument = vi.fn();
  const src = source(vi.fn(), [], undefined, [{ id: 'chat-1', title: 'Chat', messages: [
    { id: 'm1', role: 'tool', content: JSON.stringify({ id: 'doc-1', name: 'bracket.py' }), toolName: 'run_model' },
  ] }]);
  renderWindow(src, { onOpenDocument });
  await waitFor(() => expect(onOpenDocument).toHaveBeenCalledWith('doc-1'));
  expect(onOpenDocument).toHaveBeenCalledTimes(1);
  expect(screen.queryByLabelText('Models')).toBeNull();
  expect(screen.getByRole('button', { name: 'Show models' })).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Show models' }));
  const panel = await screen.findByLabelText('Models');
  expect(panel.textContent).toContain('bracket.py');
  expect(document.querySelector('[data-agent-models]')).toBeNull();
  await user.click(screen.getByRole('button', { name: 'Hide models' }));
  expect(screen.queryByLabelText('Models')).toBeNull();
  await user.click(screen.getByRole('button', { name: 'Show models' }));
  await user.click(screen.getByRole('button', { name: 'bracket.py' }));
  expect(onOpenDocument).toHaveBeenCalledTimes(2);
});

it('shows selected-element reference chips and sends them as Selected: lines, clearing on send', async () => {
  const user = userEvent.setup({ skipHover: true });
  const runChat = vi.fn(async () => ({ ...chat, messages: [{ id: 'm1', role: 'assistant', content: 'done' }] }));
  const onClearReferences = vi.fn();
  const references = [{ resource: { kind: 'cad-model', path: 'bracket' }, target: { kind: 'cad-selector', selectors: ['face:3'] } }];
  renderWindow(source(runChat), { references, nameReference: () => 'base · face 3', onClearReferences });
  await openChat(user);
  expect(screen.getByText('base · face 3')).toBeTruthy();
  expect(document.querySelector('[data-agent-reference-chips]')).toBeTruthy();
  const composer = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' });
  await user.type(composer, 'round it');
  await user.click(screen.getByRole('button', { name: 'Send' }));
  await waitFor(() => expect(runChat).toHaveBeenCalledWith(chat.id, 'Selected: base · face 3\n\nround it'));
  await waitFor(() => expect(onClearReferences).toHaveBeenCalledTimes(1));
});

it('renders referenceChips labels and clears the selection from a chip X', async () => {
  const user = userEvent.setup({ skipHover: true });
  const onClearReferences = vi.fn();
  renderWindow(source(vi.fn()), {
    references: [{ resource: { kind: 'cad-model', path: 'bracket' }, target: { kind: 'cad-selector', selectors: ['face:1'] } }],
    referenceChips: [{ key: 'face:1', label: '6 faces' }],
    onClearReferences,
  });
  await openChat(user);
  expect(screen.getByText('6 faces')).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Remove 6 faces' }));
  expect(onClearReferences).toHaveBeenCalledTimes(1);
});

it('plus button opens the hidden file input, previews added files, and X removes them', async () => {
  const user = userEvent.setup({ skipHover: true });
  const createSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:preview-1');
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  const clickSpy = vi.spyOn(HTMLInputElement.prototype, 'click').mockImplementation(() => {});
  renderWindow(source(vi.fn()));
  await screen.findByRole('button', { name: 'Attach files' });
  await user.click(screen.getByRole('button', { name: 'Attach files' }));
  expect(clickSpy).toHaveBeenCalled();
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  expect(input.getAttribute('accept')).toContain('image/*');
  await user.upload(input, new File(['hello'], 'notes.txt', { type: 'text/plain' }));
  expect(await screen.findByText('notes.txt')).toBeTruthy();
  await user.upload(input, new File([new Uint8Array([1, 2, 3])], 'sketch.png', { type: 'image/png' }));
  const thumb = await screen.findByAltText('sketch.png');
  expect(thumb.className).toContain('h-10');
  await user.click(screen.getByRole('button', { name: 'Remove notes.txt' }));
  expect(screen.queryByText('notes.txt')).toBeNull();
  await user.click(screen.getByRole('button', { name: 'Remove sketch.png' }));
  expect(screen.queryByAltText('sketch.png')).toBeNull();
  createSpy.mockRestore();
});

it('pasting an image file attaches it', async () => {
  const user = userEvent.setup({ skipHover: true });
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:pasted');
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  renderWindow(source(vi.fn()));
  const composer = await screen.findByRole('textbox', { name: "Describe a change or new asset you want to create" });
  const file = new File([new Uint8Array([9])], 'pasted.png', { type: 'image/png' });
  fireEvent.paste(composer, { clipboardData: { files: [file], items: [] } });
  expect(await screen.findByAltText('pasted.png')).toBeTruthy();
});

it('submit sends attachments through runChatStream and clears them on done', async () => {
  const user = userEvent.setup({ skipHover: true });
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:send-1');
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  let emit; let release;
  const runChatStream = vi.fn((_id, _content, _attachments, onEvent) => { emit = onEvent; return new Promise(resolve => { release = resolve; }); });
  renderWindow(source(vi.fn(), [], runChatStream));
  await openChat(user);
  const composer = await screen.findByRole('textbox', { name: "Describe a change or new asset you want to create" });
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  await user.upload(input, new File(['notes'], 'notes.txt', { type: 'text/plain' }));
  expect(await screen.findByText('notes.txt')).toBeTruthy();
  await user.type(composer, 'Look at this');
  await user.click(screen.getByRole('button', { name: 'Send' }));
  await waitFor(() => expect(runChatStream).toHaveBeenCalledTimes(1));
  expect(runChatStream.mock.calls[0][0]).toBe(chat.id);
  expect(runChatStream.mock.calls[0][1]).toBe('Look at this');
  expect(runChatStream.mock.calls[0][2]).toEqual([{ name: 'notes.txt', kind: 'text', text: 'notes' }]);
  expect(typeof runChatStream.mock.calls[0][3]).toBe('function');
  emit('done', { chat: { ...chat, messages: [
    { id: 'u1', role: 'user', content: 'Look at this', attachments: [
      { name: 'sketch.png', kind: 'image', mime: 'image/png', dataBase64: 'QUJD' },
      { name: 'notes.txt', kind: 'text', text: 'notes' },
    ] },
    { id: 'm1', role: 'assistant', content: 'Seen it.' },
  ] } });
  release();
  await waitFor(() => expect(document.querySelector('[data-agent-attachments]')).toBeNull());
  const sentThumb = await screen.findByAltText('sketch.png');
  expect(sentThumb.getAttribute('src')).toBe('data:image/png;base64,QUJD');
  expect(sentThumb.className).toContain('h-16');
  expect(document.querySelector('[data-agent-attachment-chip="notes.txt"]')).toBeTruthy();
});

it('attachment remove is blocked while a home submit is creating the chat', async () => {
  const user = userEvent.setup({ skipHover: true });
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:busy-1');
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  let resolveCreateChat;
  const src = source(vi.fn(async () => ({ ...chat, id: 'chat-2', messages: [] })));
  src.createChat = vi.fn(() => new Promise(resolve => { resolveCreateChat = resolve; }));
  renderWindow(src);
  const composer = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' });
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  await user.upload(input, new File(['notes'], 'notes.txt', { type: 'text/plain' }));
  expect(await screen.findByText('notes.txt')).toBeTruthy();
  await user.type(composer, 'Look at this');
  await user.click(screen.getByRole('button', { name: 'Send' }));
  await waitFor(() => expect(src.createChat).toHaveBeenCalledWith(project.id));
  const remove = await screen.findByRole('button', { name: 'Remove notes.txt' });
  expect((remove as HTMLButtonElement).disabled).toBe(true);
  resolveCreateChat({ ...chat, id: 'chat-2', title: 'New chat', messages: [] });
  await waitFor(() => expect(src.runChat).toHaveBeenCalledTimes(1));
});

it('keeps models from listChats when getChat fails', async () => {
  const user = userEvent.setup({ skipHover: true });
  const src = source(vi.fn(), [], undefined, [{ id: 'chat-1', title: 'Chat', messages: [
    { id: 'm1', role: 'tool', content: JSON.stringify({ id: 'bent_bracket', name: 'bent_bracket.py' }), toolName: 'run_model' },
  ] }]);
  src.getChat = vi.fn(async () => { throw new Error('gone'); });
  renderWindow(src);
  await user.click(await screen.findByRole('button', { name: 'Show models' }));
  expect(await screen.findByRole('button', { name: 'bent_bracket.py' })).toBeTruthy();
});

const homeListClass = () => document.querySelector('[data-agent-home-list]').className;

it('keeps the home log visible on mouse-leave while the prompt is focused, hides it on blur, and refocus reveals it', async () => {
  renderWindow(source(vi.fn()));
  await screen.findByRole('button', { name: /Chat/ });
  const win = document.querySelector('[data-agent-chat]');
  const composer = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' });
  expect(homeListClass()).toContain('opacity-100');
  fireEvent.focus(composer);
  fireEvent.mouseLeave(win);
  expect(homeListClass()).toContain('opacity-100');
  fireEvent.blur(composer, { relatedTarget: document.body });
  await waitFor(() => expect(homeListClass()).toContain('opacity-0'));
  fireEvent.focus(composer);
  await waitFor(() => expect(homeListClass()).toContain('opacity-100'));
});

// JPEG re-encoding is mocked at the browser primitives jsdom cannot run:
// `Image` (decode + natural dimensions), `HTMLCanvasElement.getContext` /
// `toBlob` (draw + encode), and `URL.createObjectURL`. `toBlob` hands back a
// blob whose bytes start with the JPEG magic `FF D8 FF`, so tests can prove
// the stored `dataBase64` is really JPEG, not the uploaded PNG bytes.
const JPEG_BYTES = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10, 0x01, 0x02]);
const base64ToBytes = (base64) => Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));

function installJpegMocks({ width = 4000, height = 2000, decodeFails = false } = {}) {
  const originalImage = globalThis.Image;
  const toBlobCalls = [];
  const context = { drawImage: vi.fn() };
  const createSpy = vi.spyOn(URL, 'createObjectURL').mockImplementation(() => `blob:mock-${createSpy.mock.calls.length + 1}`);
  const revokeSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  const getContextSpy = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context);
  const toBlobSpy = vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(function (callback, type, quality) {
    toBlobCalls.push({ width: this.width, height: this.height, type, quality });
    callback(new Blob([JPEG_BYTES], { type: 'image/jpeg' }));
  });
  class FakeImage {
    naturalWidth = 0; naturalHeight = 0; _src = '';
    async decode() {
      if (decodeFails) throw new Error('cannot decode');
      this.naturalWidth = width; this.naturalHeight = height;
    }
    set src(value) { this._src = value; }
    get src() { return this._src; }
  }
  globalThis.Image = FakeImage;
  return {
    toBlobCalls, context, createSpy, revokeSpy, getContextSpy, toBlobSpy,
    restore() {
      globalThis.Image = originalImage;
      createSpy.mockRestore(); revokeSpy.mockRestore(); getContextSpy.mockRestore(); toBlobSpy.mockRestore();
    },
  };
}

it('convertImageToJpeg re-encodes, caps the longest side at 2048, and keeps smaller images at full size', async () => {
  const mocks = installJpegMocks({ width: 4000, height: 2000 });
  try {
    const converted = await convertImageToJpeg(new File([new Uint8Array([1, 2, 3])], 'sketch.png', { type: 'image/png' }));
    expect(converted.blob.type).toBe('image/jpeg');
    expect(base64ToBytes(converted.dataBase64)).toEqual(JPEG_BYTES);
    expect(mocks.toBlobCalls).toEqual([{ width: 2048, height: 1024, type: 'image/jpeg', quality: 0.9 }]);
    expect(mocks.context.drawImage).toHaveBeenCalledTimes(1);
  } finally { mocks.restore(); }
  const small = installJpegMocks({ width: 800, height: 600 });
  try {
    const converted = await convertImageToJpeg(new File([new Uint8Array([1])], 'small.png', { type: 'image/png' }));
    expect(base64ToBytes(converted.dataBase64)).toEqual(JPEG_BYTES);
    expect(small.toBlobCalls).toEqual([{ width: 800, height: 600, type: 'image/jpeg', quality: 0.9 }]);
  } finally { small.restore(); }
});

it('attaching a PNG stores and sends a JPEG attachment with JPEG magic bytes', async () => {
  const user = userEvent.setup({ skipHover: true });
  const runChat = vi.fn(async () => ({ ...chat, messages: [{ id: 'm1', role: 'assistant', content: 'done' }] }));
  const mocks = installJpegMocks();
  try {
    renderWindow(source(runChat));
    await openChat(user);
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, new File([new Uint8Array([1, 2, 3])], 'sketch.png', { type: 'image/png' }));
    expect(await screen.findByAltText('sketch.png')).toBeTruthy();
    const composer = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' });
    await user.type(composer, 'Look at this');
    await user.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(runChat).toHaveBeenCalledTimes(1));
    const attachments = runChat.mock.calls[0][2];
    expect(attachments).toEqual([{ name: 'sketch.png', kind: 'image', mime: 'image/jpeg', dataBase64: expect.any(String) }]);
    expect(base64ToBytes(attachments[0].dataBase64).slice(0, 3)).toEqual(new Uint8Array([0xff, 0xd8, 0xff]));
  } finally { mocks.restore(); }
});

it('falls back to the raw bytes when the browser cannot decode an image', async () => {
  const user = userEvent.setup({ skipHover: true });
  const runChat = vi.fn(async () => ({ ...chat, messages: [{ id: 'm1', role: 'assistant', content: 'done' }] }));
  const mocks = installJpegMocks({ decodeFails: true });
  try {
    renderWindow(source(runChat));
    await openChat(user);
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, new File([new Uint8Array([1, 2, 3])], 'sketch.png', { type: 'image/png' }));
    expect(await screen.findByAltText('sketch.png')).toBeTruthy();
    const composer = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' });
    await user.type(composer, 'Look at this');
    await user.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(runChat).toHaveBeenCalledTimes(1));
    expect(runChat.mock.calls[0][2]).toEqual([{ name: 'sketch.png', kind: 'image', mime: 'image/png', dataBase64: 'AQID' }]);
  } finally { mocks.restore(); }
});

function setScrollMetrics(element, { scrollTop, scrollHeight, clientHeight }) {
  for (const [name, value] of Object.entries({ scrollTop, scrollHeight, clientHeight })) {
    Object.defineProperty(element, name, { configurable: true, writable: true, value });
  }
}

const maskOf = (selector) => document.querySelector(selector)?.style.maskImage ?? '';

it('home list has no top fade when content fits', async () => {
  renderWindow(source(vi.fn()));
  await screen.findByRole('button', { name: /Chat/ });
  await waitFor(() => expect(document.querySelector('[data-agent-home-list]')).toBeTruthy());
  expect(maskOf('[data-agent-home-list]')).toBe('');
});

it('home list has no top fade at the top of overflow, and a fade once scrolled down', async () => {
  renderWindow(source(vi.fn()));
  await screen.findByRole('button', { name: /Chat/ });
  const homeList = document.querySelector('[data-agent-home-list]');
  setScrollMetrics(homeList, { scrollTop: 0, scrollHeight: 999, clientHeight: 100 });
  fireEvent.scroll(homeList);
  expect(maskOf('[data-agent-home-list]')).toBe('');
  setScrollMetrics(homeList, { scrollTop: 40, scrollHeight: 999, clientHeight: 100 });
  fireEvent.scroll(homeList);
  await waitFor(() => expect(maskOf('[data-agent-home-list]')).toContain('linear-gradient'));
});

it('thread has no top fade at the top of overflow, and a fade once scrolled down', async () => {
  const user = userEvent.setup({ skipHover: true });
  renderWindow(source(vi.fn(), [{ id: 'm1', role: 'user', content: 'hello', created: nowSec }]));
  await openChat(user);
  const viewport = document.querySelector('[data-slot="scroll-area-viewport"]');
  expect(viewport).toBeTruthy();
  setScrollMetrics(viewport, { scrollTop: 0, scrollHeight: 999, clientHeight: 100 });
  fireEvent.scroll(viewport);
  expect(maskOf('[data-agent-thread]')).toBe('');
  setScrollMetrics(viewport, { scrollTop: 40, scrollHeight: 999, clientHeight: 100 });
  fireEvent.scroll(viewport);
  await waitFor(() => expect(maskOf('[data-agent-thread]')).toContain('linear-gradient'));
  setScrollMetrics(viewport, { scrollTop: 0, scrollHeight: 999, clientHeight: 100 });
  fireEvent.scroll(viewport);
  await waitFor(() => expect(maskOf('[data-agent-thread]')).toBe(''));
});

it('hides the home log on pointerdown outside the window, keeps it on pointerdown inside, and re-shows on hover', async () => {
  renderWindow(source(vi.fn()));
  await screen.findByRole('button', { name: /Chat/ });
  const win = document.querySelector('[data-agent-chat]');
  expect(homeListClass()).toContain('opacity-100');
  fireEvent.pointerDown(win);
  expect(homeListClass()).toContain('opacity-100');
  fireEvent.pointerDown(document.body);
  await waitFor(() => expect(homeListClass()).toContain('opacity-0'));
  expect(homeListClass()).toContain('pointer-events-none');
  fireEvent.mouseEnter(win);
  await waitFor(() => expect(homeListClass()).toContain('opacity-100'));
});

it('hides the home log on pointerdown outside the window even while the prompt is focused', async () => {
  renderWindow(source(vi.fn()));
  await screen.findByRole('button', { name: /Chat/ });
  const composer = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' });
  fireEvent.focus(composer);
  expect(homeListClass()).toContain('opacity-100');
  fireEvent.pointerDown(document.body);
  await waitFor(() => expect(homeListClass()).toContain('opacity-0'));
});

it('keeps the home log visible on blur while hovered, and hides it when the mouse leaves', async () => {
  renderWindow(source(vi.fn()));
  await screen.findByRole('button', { name: /Chat/ });
  const win = document.querySelector('[data-agent-chat]');
  const composer = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' });
  fireEvent.mouseEnter(win);
  fireEvent.focus(composer);
  fireEvent.blur(composer, { relatedTarget: document.body });
  expect(homeListClass()).toContain('opacity-100');
  fireEvent.mouseLeave(win);
  await waitFor(() => expect(homeListClass()).toContain('opacity-0'));
});

const QUESTIONS = [
  { id: 'q1', question: 'Which material?', options: [{ label: 'Steel', value: 'Steel' }, { label: 'Aluminium', value: 'Aluminium' }], allowFreeText: false },
  { id: 'q2', question: 'Which finish?', options: [{ label: 'Matte', value: 'Matte' }, { label: 'Gloss', value: 'Gloss' }], allowFreeText: false },
];

it('shows the questionnaire on a questions event: answers advance, Back returns, last answer resumes', async () => {
  const user = userEvent.setup({ skipHover: true });
  let emit; let release;
  const runChatStream = vi.fn((_id, _content, onEvent) => { emit = onEvent; return new Promise(resolve => { release = resolve; }); });
  const answerChatStream = vi.fn(async (_id, _answers, onEvent) => {
    onEvent('accepted', { chatId: chat.id });
    onEvent('done', { chat: { ...chat, messages: [{ id: 'm1', role: 'assistant', content: 'Building it.' }] } });
  });
  renderWindow(source(vi.fn(), [], runChatStream, undefined, answerChatStream));
  await openChat(user);
  const composer = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' });
  await user.type(composer, 'Make a bracket');
  await user.click(screen.getByRole('button', { name: 'Send' }));
  await waitFor(() => expect(runChatStream).toHaveBeenCalledTimes(1));
  emit('questions', { id: 'call-q', name: 'ask_questions', questions: QUESTIONS });
  release();
  const panel = await screen.findByRole('region', { name: 'Follow-up questions' });
  expect(panel.contains(document.querySelector('[data-agent-question="q1"]'))).toBe(true);
  expect(screen.getByText('Question 1 of 2')).toBeTruthy();
  // The composer is blocked while the questionnaire is open.
  const composerEl = await screen.findByRole('textbox', { name: 'Describe a change or new asset you want to create' }) as HTMLTextAreaElement;
  expect(composerEl.disabled).toBe(true);
  await user.click(screen.getByRole('button', { name: 'Steel' }));
  expect(await screen.findByText('Which finish?')).toBeTruthy();
  expect(screen.getByText('Question 2 of 2')).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Back' }));
  expect(await screen.findByText('Which material?')).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Steel' }));
  await user.click(await screen.findByRole('button', { name: 'Gloss' }));
  await waitFor(() => expect(answerChatStream).toHaveBeenCalledTimes(1));
  expect(answerChatStream.mock.calls[0][0]).toBe(chat.id);
  expect(answerChatStream.mock.calls[0][1]).toEqual([
    { questionId: 'q1', answer: 'Steel' },
    { questionId: 'q2', answer: 'Gloss' },
  ]);
  await waitFor(() => expect(document.querySelector('[data-agent-questionnaire]')).toBeNull());
});

it('questionnaire close dismisses the panel without answering, and pending questions reappear on reopen', async () => {
  const user = userEvent.setup({ skipHover: true });
  const src = source(vi.fn(), [], undefined, [{ id: chat.id, title: chat.title, messages: [], pending: { toolCallId: 'call-q', questions: QUESTIONS } }]);
  src.getChat = vi.fn(async () => ({ id: chat.id, title: chat.title, messages: [], pending: { toolCallId: 'call-q', questions: QUESTIONS } }));
  renderWindow(src);
  await openChat(user);
  await screen.findByRole('region', { name: 'Follow-up questions' });
  await user.click(screen.getByRole('button', { name: 'Close questions' }));
  await waitFor(() => expect(document.querySelector('[data-agent-questionnaire]')).toBeNull());
  // Reopening the chat re-shows the still-pending questions.
  await user.click(screen.getByRole('button', { name: 'Back to chats' }));
  await user.click(await screen.findByRole('button', { name: /Chat/ }));
  await screen.findByRole('region', { name: 'Follow-up questions' });
});
