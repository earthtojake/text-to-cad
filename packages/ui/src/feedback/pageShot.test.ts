import { afterEach, expect, it, vi } from 'vitest';
import { domToCanvas } from 'modern-screenshot';
import { takePageShot } from './pageShot.js';

// The rasteriser, as the page calls it: what it was asked for is read back, and what the view's canvas gave it.
vi.mock('modern-screenshot', () => ({ domToCanvas: vi.fn() }));
afterEach(() => { document.body.innerHTML = ''; vi.mocked(domToCanvas).mockReset(); });

function page() {
  document.body.innerHTML = `<div class="text-to-cad-file-viewer"><header data-viewer-navbar>bracket.stl</header>
    <div data-cad-canvas-box><canvas data-cad-view id="view"></canvas></div><div role="alert" data-viewer-alert-card>Couldn’t load</div></div>
    <div data-slot="dialog-overlay"></div><div data-slot="dialog-content" role="dialog">Send feedback</div>
    <div data-radix-popper-content-wrapper><div role="tooltip">Feedback</div></div>`;
  const view = document.getElementById('view') as HTMLCanvasElement;
  view.getBoundingClientRect = () => ({ width: 800, height: 600 }) as DOMRect;
  return view;
}
const made = { toBlob: (done: (blob: Blob) => void) => done(new Blob(['png'], { type: 'image/png' })) };

it('pictures the page\'s body as large as the window, the view\'s own capture in its canvas\'s place, the dialogs and hints left out', async () => {
  const canvas = page();
  const own = canvas.toDataURL;
  let asked: Parameters<typeof domToCanvas> | null = null, given = '';
  vi.mocked(domToCanvas).mockImplementation(async (...args) => {
    asked = args;
    // The page is read: the view's canvas gives the renderer's picture, then its own again.
    given = canvas.toDataURL();
    await args[1]!.onCloneNode!(document.body);
    return made as unknown as HTMLCanvasElement;
  });
  const view = vi.fn(async () => new Blob(['view'], { type: 'image/png' }));
  const shot = takePageShot({ view });
  await shot.taken;
  expect(await (await shot.picture).text()).toBe('png');
  const [node, options] = asked!;
  expect(node).toBe(document.body);
  expect([options!.width, options!.height, options!.font]).toEqual([window.innerWidth, window.innerHeight, false]);
  expect([view.mock.calls.length, given]).toEqual([1, `data:image/png;base64,${btoa('view')}`]);
  expect(canvas.toDataURL).toBe(own);
  const kept = (selector: string) => options!.filter!(document.querySelector(selector)!);
  expect(['[data-viewer-navbar]', '[data-viewer-alert-card]', '#view', '[data-slot="dialog-content"]', '[data-slot="dialog-overlay"]', '[data-radix-popper-content-wrapper]']
    .map(kept)).toEqual([true, true, true, false, false, false]);
  // Nothing is asked of another origin: such an image is drawn blank; the page's own, a blob's and a data URL's are read.
  expect(await options!.fetchFn!('https://elsewhere.example/a.png')).toMatch(/^data:image\/png;base64,/u);
  expect(await Promise.all(['/thumb.png', 'blob:x', 'data:image/png;base64,AA=='].map(url => options!.fetchFn!(url)))).toEqual([false, false, false]);
});

it('draws the page without the view\'s picture where there is no view or it does not come, and refuses where the page cannot be drawn', async () => {
  const canvas = page();
  let given = '';
  vi.mocked(domToCanvas).mockImplementation(async () => { given = String(Object.getOwnPropertyDescriptor(canvas, 'toDataURL')); return made as unknown as HTMLCanvasElement; });
  await takePageShot().picture;
  expect(given).toBe('undefined');
  await takePageShot({ view: async () => { throw new Error('the view is gone'); } }).picture;
  expect(given).toBe('undefined');
  vi.mocked(domToCanvas).mockRejectedValue(new Error('no canvas'));
  const shot = takePageShot();
  await shot.taken;
  await expect(shot.picture).rejects.toThrow('no canvas');
});

it('says no path of this machine in the picture: an alert card as its report does, any other path by its name, the page itself untouched', async () => {
  const file = '/Users/ada/x/part.step';
  document.body.innerHTML = `<header data-viewer-navbar title="${file}">part.step</header>
    <aside><p>Opened from /Users/ada/x/</p><input value="${file}"></aside>
    <div role="alert" data-viewer-alert-card data-alert-file="${file}"><h2>Couldn’t load the model</h2>
      <p>“<span>${file}</span>” could not be loaded.</p><p>cannot read ${file}</p>
      <pre>File: ${file}\n  File "/Users/ada/.venv/lib/site-packages/build.py", line 9\n  /opt/tools/lib/run.py</pre></div>`;
  const live = document.body.innerHTML;
  let copy!: HTMLElement;
  vi.mocked(domToCanvas).mockImplementation(async (node, options) => {
    copy = (node as HTMLElement).cloneNode(true) as HTMLElement;
    await options!.onCloneNode!(copy);
    return made as unknown as HTMLCanvasElement;
  });
  await takePageShot().picture;
  const said = `${copy.textContent} ${[...copy.querySelectorAll('*')].flatMap(element => element.getAttributeNames().map(name => element.getAttribute(name))).join(' ')}`;
  expect(said).not.toContain('/Users/ada');
  expect(said).not.toContain('/x/');
  // The card's words are its report's (`alertReport`): a path it does not name keeps its directories but not the home.
  const card = copy.querySelector('[data-viewer-alert-card]')!;
  expect([...card.querySelectorAll('p, pre')].map(part => part.textContent)).toEqual([
    '“part.step” could not be loaded.', 'cannot read part.step',
    'File: part.step\n  File "~/.venv/lib/site-packages/build.py", line 9\n  /opt/tools/lib/run.py',
  ]);
  expect(card.hasAttribute('data-alert-file')).toBe(false);
  // A box of the card whose words got shorter takes the height they need, not the one the page drew it at.
  expect([card, card.querySelector('pre')!].map(box => (box as HTMLElement).style.height)).toEqual(['auto', 'auto']);
  expect([copy.querySelector('header')!.title, copy.querySelector('aside p')!.textContent, copy.querySelector('input')!.getAttribute('value')])
    .toEqual(['part.step', 'Opened from x', 'part.step']);
  expect(document.body.innerHTML).toBe(live);
});
