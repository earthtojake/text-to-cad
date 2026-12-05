import type { ClipboardPort } from '@cad/ui/host';
import { copyImageBlobToClipboard, copyTextToClipboard } from './browserClipboard.js';

export function browserClipboardSupportsImages(): boolean {
  return typeof globalThis.navigator?.clipboard?.write === 'function' && typeof ClipboardItem === 'function';
}

/** Start write during the gesture; deferred PNG encoding stays inside ClipboardItem. */
function writeContent({ text, image }: { text?: string; image?: Blob | Promise<Blob> }): Promise<void> {
  if (image === undefined) return copyTextToClipboard(text ?? '');
  if (text === undefined) return copyImageBlobToClipboard(image).then(() => {});
  const clipboard = navigator.clipboard;
  if (!clipboard?.write || typeof ClipboardItem !== 'function') return Promise.reject(new Error('This browser cannot copy text and an image together. Copy them separately.'));
  const png = Promise.resolve(image).then(blob => {
    if (blob.type !== 'image/png') throw new Error('Prompt image must be a PNG.');
    return blob;
  });
  try {
    const item = new ClipboardItem({ 'text/plain': new Blob([text], { type: 'text/plain' }), 'image/png': png });
    const written = clipboard.write([item]);
    return written.catch(error => { void png.catch(() => {}); throw error; });
  } catch (error) { void png.catch(() => {}); return Promise.reject(error); }
}

/** The browser's clipboard: the host port, and the one write only the web's prompt delivery uses. */
export type WebClipboard = ClipboardPort & { writeContent?(content: { text?: string; image?: Blob | Promise<Blob> }): Promise<void> };

/**
 * The engine's page's: a picture goes onto this computer's clipboard through the engine, which asks the browser for no
 * permission; where the engine has no clipboard to put it on (`501`: Windows, a Linux with no clipboard tool or no
 * display) or cannot be reached, onto the browser's own, as a PNG clipboard item.
 */
export const browserClipboard: WebClipboard = {
  writeText: copyTextToClipboard,
  async writeImage(image) {
    const png = await image;
    if (png.type !== 'image/png') throw new Error('Screenshot must be a PNG.');
    let response: Response;
    try {
      response = await fetch('/api/local/clipboard', { method: 'POST', headers: { 'x-cad-viewer': '1', 'content-type': 'image/png' }, body: png });
    } catch {
      await copyImageBlobToClipboard(png);
      return;
    }
    if (response.status === 501) {
      await copyImageBlobToClipboard(png);
      return;
    }
    if (!response.ok) {
      const detail = await response.json().catch(() => null);
      throw new Error(detail?.error || 'Could not copy screenshot to the local clipboard.');
    }
  },
  get writeContent() { return browserClipboardSupportsImages() ? writeContent : undefined; },
};

/**
 * A page with no engine behind it (a share's, `BundleApp.tsx`): every copy the browser's own clipboard, a picture
 * as a PNG clipboard item, as the service it is served from keeps no clipboard of this computer's.
 */
export const pageClipboard: WebClipboard = {
  writeText: copyTextToClipboard,
  async writeImage(image) { await copyImageBlobToClipboard(image); },
  get writeContent() { return browserClipboardSupportsImages() ? writeContent : undefined; },
};
