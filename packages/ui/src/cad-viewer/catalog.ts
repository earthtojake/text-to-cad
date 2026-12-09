import type { CadDocument, CadDocuments, Workspace } from '@cad/core/client';
import { documentPage } from '@cad/core/lib/documentPages.js';
import type { ClipboardPort } from '../host/types.js';
import type { FileActions, FileMetadata, FileSource } from '../file-viewer/types.js';

/**
 * `@cad/ui/catalog`: CAD documents as the viewer reads them -- by the ref a view names (a document's id; a share's
 * `/<its name>`), opened through the page's documents (`CadDocuments`) -- and what a host does with a file on this
 * computer. Pure -- no React and no transport -- so a host's adapters and their unit tests import it alone. Every path is
 * absolute, in forward slashes, in every app.
 */

/** `path` in the viewer's one spelling: forward slashes, and no trailing one but the top's (`/`, `C:/`). */
export function normalizePath(path: string): string {
  const slashed = String(path || '').trim().replace(/\\/g, '/');
  const trimmed = slashed.replace(/\/+$/, '');
  return trimmed === '' ? (slashed ? '/' : '') : /^[A-Za-z]:$/.test(trimmed) ? `${trimmed}/` : trimmed;
}

/** The last part of `path`: a file's name. */
export function baseName(path: string): string {
  const normal = normalizePath(path);
  return normal.slice(normal.lastIndexOf('/') + 1) || normal;
}

/** A file's name as the viewer labels it to a person (`lib/fileLabel.ts`). */
export { fileLabel, fileLabels } from '../lib/fileLabel.js';

/** `name` inside the folder `folder`. */
export function joinPath(folder: string, name: string): string {
  const base = normalizePath(folder);
  return base.endsWith('/') ? `${base}${name}` : `${base}/${name}`;
}

/**
 * The files a view reads: a document, opened by the ref the view names it by -- ONE read, which the view's renderer
 * takes as its own first open (`keep`) -- told to `opened` as it is, and described for the file viewer: its file (its
 * path on this computer where the backend knows one, else the ref), its name, its own file's size, its version.
 */
export function createCadFileSource(documents: CadDocuments, { id = 'local', opened }: { id?: string; opened?(ref: string, document: CadDocument): void } = {}): FileSource {
  return {
    id,
    async stat(ref, { signal }): Promise<FileMetadata> {
      const document = await documents.open(ref, { signal, keep: true });
      signal.throwIfAborted();
      opened?.(ref, document);
      const path = document.local?.path ? normalizePath(document.local.path) : ref;
      return { path, name: document.name, kind: 'file', size: document.files[0]?.size ?? 0,
        extension: document.name.split('.').pop()?.toLowerCase() || '', mediaType: 'cad', revision: document.version };
    },
  };
}

/**
 * The file menu's host actions for a document, through its service's workspace: its path to the clipboard, where the
 * service is a computer of the asker's and a document is a file with a path (`workspace.computer`); the file shown in
 * the file manager where the computer has one (`workspace.computer.reveal`); Copy link, the page's own
 * address with a fresh link (`<origin>/<document id>?token=<link>`, `origin` the engine's own: the page's on the web,
 * the launch's in the CAD app, never a tunnel's), where the service gives links (`workspace.computer.link`) and the
 * host knows that origin; and Open in's apps, where the service opens a document in them (`workspace.openIn`). Each is
 * there exactly where its feature's member is. A file is named by the id its row or its view carries.
 */
export function createCadFileActions({ workspace, clipboard, origin }: {
  workspace: Workspace; clipboard: Pick<ClipboardPort, 'writeText'>; origin?: string | (() => string) | null;
}): FileActions {
  const { computer, openIn } = workspace;
  const reveal = computer?.reveal ?? null, link = computer?.link ?? null;
  const idOf = (entry: { id?: string }) => {
    if (!entry.id) throw new Error('This document has no page to link to yet.');
    return entry.id;
  };
  return {
    ...(workspace.server.platform ? { platform: workspace.server.platform } : {}),
    perform: {
      ...(computer ? { 'copy-path': (entry: { path: string }) => clipboard.writeText(normalizePath(entry.path)) } : {}),
      ...(reveal ? { reveal: (entry: { path: string }) => reveal(normalizePath(entry.path)) } : {}),
      ...(link && origin ? { 'copy-link': async (entry: { path: string; id?: string }) => {
        const id = idOf(entry);
        const at = (typeof origin === 'function' ? origin() : origin).replace(/\/+$/, '');
        // The address still on its way: a host's clipboard starts the write inside the press that asked for it (a
        // browser refuses one begun after the link's request), then fills it in.
        await clipboard.writeText(link().then(({ link: token }) => `${at}${documentPage(id)}?token=${encodeURIComponent(token)}`));
      } } : {}),
    },
    // Open in: the computer's apps, where the service opens a document's files in them.
    ...(openIn ? {
      apps: async (entry: { id?: string }, options: { signal?: AbortSignal } = {}) => (entry.id ? openIn.apps(entry.id, options) : null),
      openApp: async (entry: { id?: string }, target: string, app: string) => openIn.open(idOf(entry), target, app),
    } : {}),
  };
}
