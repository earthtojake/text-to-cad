import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { ProjectsSection } from '../../dist/studio/ProjectsSection.js';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function source(projects = [{ id: 'p1', name: 'Bracket', files: [], updated: Date.now() / 1000 - 3600 }]) {
  return {
    listProjects: vi.fn(async () => projects),
    createProject: vi.fn(async name => ({ id: 'p2', name, files: [], updated: Date.now() / 1000 })),
    listChats: vi.fn(async () => [{ id: 'c1', title: 'Chat' }, { id: 'c2', title: 'Chat 2' }]),
  };
}

it('renders projects with chat count and last updated, and opens one on click', async () => {
  const user = userEvent.setup({ skipHover: true });
  const onOpenProject = vi.fn();
  render(<ProjectsSection source={source()} onOpenProject={onOpenProject} />);
  const card = await screen.findByRole('button', { name: 'Open project Bracket' });
  expect(card.textContent).toContain('2 chats');
  expect(card.textContent).toContain('1h ago');
  await user.click(card);
  expect(onOpenProject).toHaveBeenCalledWith(expect.objectContaining({ id: 'p1', name: 'Bracket' }));
});

it('shows the most recent model\'s thumbnail with a folder overlay, mirroring a Recent card', async () => {
  const loadThumbnail = vi.fn(async () => 'data:thumb');
  const models = [
    { path: '/work/old.step', name: 'old.step', thumbnail: 'old.png', updated: Date.now() / 1000 - 7200, opened: null, missing: false },
    { path: '/work/new.step', name: 'new.step', thumbnail: 'new.png', updated: Date.now() / 1000 - 3600, opened: null, missing: false },
  ];
  const project = { id: 'p1', name: 'Bracket', files: ['/work/old.step', '/work/new.step'], updated: Date.now() / 1000 - 3600 };
  render(<ProjectsSection source={source([project])} onOpenProject={vi.fn()} models={models} loadThumbnail={loadThumbnail} />);
  const card = await screen.findByRole('button', { name: 'Open project Bracket' });
  // The newest model's picture, through the home's thumbnail loader, over the card's footer.
  await waitFor(() => expect(card.querySelector('.cad-library-thumbnail img')?.getAttribute('src')).toBe('data:thumb'));
  expect(loadThumbnail).toHaveBeenCalledWith(expect.objectContaining({ name: 'new.step' }));
  expect(card.querySelector('.cad-library-folder-overlay svg.lucide-folder')).toBeTruthy();
  expect(card.parentElement?.className).toContain('cad-library-card');
  expect(card.querySelector('.cad-library-body .cad-library-label')?.textContent).toBe('Bracket');
  expect(card.querySelector('.cad-library-body .cad-library-status')?.textContent).toContain('2 chats');
});

it('shows a neutral preview with a folder icon and no image for a project with no models', async () => {
  render(<ProjectsSection source={source()} onOpenProject={vi.fn()} models={[]} />);
  const card = await screen.findByRole('button', { name: 'Open project Bracket' });
  expect(card.querySelector('.cad-library-thumbnail img')).toBeNull();
  expect(card.querySelector('.cad-library-folder-overlay svg.lucide-folder')).toBeTruthy();
});

it('shows the project count in the heading, and omits it when empty', async () => {
  const { unmount } = render(<ProjectsSection source={source([
    { id: 'p1', name: 'Bracket', files: [], updated: Date.now() / 1000 - 3600 },
    { id: 'p2', name: 'Hinge', files: [], updated: Date.now() / 1000 - 7200 },
  ])} onOpenProject={vi.fn()} />);
  await screen.findByRole('button', { name: 'Open project Hinge' });
  expect(document.querySelector('[data-studio-projects] h2 .cad-library-count')?.textContent).toBe('2');
  unmount();
  render(<ProjectsSection source={source([])} onOpenProject={vi.fn()} />);
  await screen.findByText('No projects yet. Create one to start chatting.');
  expect(document.querySelector('[data-studio-projects] h2 .cad-library-count')).toBeNull();
});

it('renders rows, not cards, in list mode and opens a project on click', async () => {
  const user = userEvent.setup({ skipHover: true });
  const onOpenProject = vi.fn();
  render(<ProjectsSection source={source([
    { id: 'p1', name: 'Bracket', files: [], updated: Date.now() / 1000 - 3600 },
    { id: 'p2', name: 'Hinge', files: [], updated: Date.now() / 1000 - 7200 },
  ])} onOpenProject={onOpenProject} layout="list" />);
  const row = await screen.findByRole('button', { name: 'Open project Bracket' });
  const list = screen.getByRole('list', { name: 'Projects' });
  expect(list.className).toContain('cad-library-list');
  expect(list.querySelectorAll('.cad-library-row')).toHaveLength(2);
  expect(list.querySelector('.cad-library-card')).toBeNull();
  expect(row.parentElement?.className).toContain('cad-library-main');
  expect(row.querySelector('.cad-library-name .cad-library-label')?.textContent).toBe('Bracket');
  expect(row.querySelector('.cad-library-status')?.textContent).toContain('2 chats');
  expect(row.querySelector('.cad-library-status')?.textContent).toContain('1h ago');
  expect(screen.getByRole('button', { name: 'New project' })).toBeTruthy();
  await user.click(row);
  expect(onOpenProject).toHaveBeenCalledWith(expect.objectContaining({ id: 'p1', name: 'Bracket' }));
});

it('renders cards in grid mode', async () => {
  render(<ProjectsSection source={source()} onOpenProject={vi.fn()} layout="grid" />);
  const card = await screen.findByRole('button', { name: 'Open project Bracket' });
  expect(card.parentElement?.className).toContain('cad-library-card');
  expect(document.querySelector('.cad-library-list')).toBeNull();
});

it('creates a project from the name form and opens it', async () => {
  const user = userEvent.setup({ skipHover: true });
  const src = source([]);
  const onOpenProject = vi.fn();
  render(<ProjectsSection source={src} onOpenProject={onOpenProject} />);
  await screen.findByText('No projects yet. Create one to start chatting.');
  // The "+" affordance sits directly next to the Projects heading, icon-only.
  const heading = screen.getByRole('heading', { name: 'Projects' });
  const add = screen.getByRole('button', { name: 'New project' });
  expect(add.textContent).toBe('');
  expect(add.querySelector('svg.lucide-plus')).toBeTruthy();
  expect(add.parentElement?.firstElementChild).toBe(heading);
  await user.click(add);
  const input = screen.getByRole('textbox', { name: 'New project name' });
  await user.type(input, 'Hinge');
  await user.click(screen.getByRole('button', { name: 'Create project' }));
  await waitFor(() => expect(onOpenProject).toHaveBeenCalledWith(expect.objectContaining({ id: 'p2', name: 'Hinge' })));
  expect(src.createProject).toHaveBeenCalledWith('Hinge');
});

it('shows input, Create and Cancel on one row, and Cancel hides the form and clears the typed name', async () => {
  const user = userEvent.setup({ skipHover: true });
  const src = source([]);
  render(<ProjectsSection source={src} onOpenProject={vi.fn()} />);
  await screen.findByText('No projects yet. Create one to start chatting.');
  await user.click(screen.getByRole('button', { name: 'New project' }));
  const input = screen.getByRole('textbox', { name: 'New project name' });
  const create = screen.getByRole('button', { name: 'Create project' });
  const cancel = screen.getByRole('button', { name: 'Cancel' });
  const form = input.closest('form');
  expect(form).toBeTruthy();
  expect(form.className).toContain('flex');
  expect(form.className).toContain('items-center');
  expect(form.className).toContain('gap-2');
  expect(form.className).not.toContain('flex-col');
  expect([...form.children]).toEqual([input, create, cancel]);
  expect(input.className).toContain('flex-1');
  expect(input.className).toContain('min-w-0');
  expect(create.getAttribute('type')).toBe('submit');
  expect(cancel.getAttribute('type')).toBe('button');
  await user.type(input, 'Hinge');
  await user.click(cancel);
  expect(screen.queryByRole('textbox', { name: 'New project name' })).toBeNull();
  expect(screen.queryByRole('button', { name: 'Create project' })).toBeNull();
  expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull();
  expect(src.createProject).not.toHaveBeenCalled();
  await user.click(screen.getByRole('button', { name: 'New project' }));
  expect((screen.getByRole('textbox', { name: 'New project name' }) as HTMLInputElement).value).toBe('');
});
