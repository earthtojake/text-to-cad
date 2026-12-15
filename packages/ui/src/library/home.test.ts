import { expect, it } from 'vitest';
import { importer, isDocument, placeOf } from '../../dist/library/home.js';
import { fakeWorkspace } from '../../dist/host/testing/workspace.js';

it('names each place of the home as the engine reads it', () => {
  expect([placeOf({ view: 'recents' }), placeOf({ view: 'pinned' }), placeOf({ view: 'project', project: 'p1' }),
    placeOf({ view: 'project', project: 'p1', path: '/STL/v3/' })]).toEqual(['recents', 'starred', 'project/p1', 'project/p1/STL/v3']);
  expect([isDocument({ folder: false, kind: 'step' }), isDocument({ folder: true, kind: null }), isDocument({ folder: false, kind: null })])
    .toEqual([true, false, false]);
});

it("Import's choosers: a file shown in place, a folder opened as a project where the page names, and one chooser that takes either", async () => {
  const chosen: unknown[] = [{ path: '/work/a.step' }, '/work/tag/STL', { path: '/work/tag/STL', folder: true }, { path: '/work/tag/b.step', folder: false }, null];
  const workspace = fakeWorkspace({ features: { computer: { pick: true, pickAny: true } }, pick: async what => {
    const next = chosen.shift();
    return what === 'file' ? (next as { path: string }).path : next;
  } });
  const shown: string[] = [];
  const imports = importer(workspace, path => { shown.push(path); })!;
  // File: the file chosen, shown here.
  expect(await imports.file()).toBe('/work/a.step');
  // Folder: the chooser opening where the page names, then the folder opened as a project.
  expect(await imports.folder!('/work/tag')).toEqual({ project: expect.objectContaining({ id: 'project-STL', root: '/work/tag/STL' }), made: true,
    folder: '/work/tag/STL' });
  // One chooser of either: a folder opened as a project, a file shown as File's is, and nothing where it was cancelled.
  expect(await imports.any!()).toEqual(expect.objectContaining({ folder: '/work/tag/STL' }));
  expect(await imports.any!()).toEqual({ file: '/work/tag/b.step' });
  expect(await imports.any!()).toBeNull();
  expect(shown).toEqual(['/work/a.step', '/work/tag/b.step']);
  expect(workspace.changed.filter(([what]) => what === 'pick' || what === 'add')).toEqual([['pick', 'file', null], ['pick', 'folder', '/work/tag'],
    ['add', '/work/tag/STL'], ['pick', 'any', null], ['add', '/work/tag/STL'], ['pick', 'any', null], ['pick', 'any', null]]);
});

it('Import is there exactly where its features are: no chooser, no Import; no chooser of either, no one button; no projects, a file alone', () => {
  const show = () => {};
  expect(importer(fakeWorkspace(), show)).toBeNull();
  expect(importer(fakeWorkspace({ features: { computer: null } }), show)).toBeNull();
  const plain = importer(fakeWorkspace({ features: { computer: { pick: true } } }), show)!;
  expect([typeof plain.file, typeof plain.folder, plain.any]).toEqual(['function', 'function', null]);
  const filesOnly = importer(fakeWorkspace({ features: { computer: { pick: true, pickAny: true }, projects: null } }), show)!;
  expect([typeof filesOnly.file, filesOnly.folder, filesOnly.any]).toEqual(['function', null, null]);
});
