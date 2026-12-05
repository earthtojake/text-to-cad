import { useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { toast } from 'sonner';
import { isEngineUnreachable, type ExportRequest, type ExportService } from '@cad/core/client';
import type { DownloadPort } from '../host/types.js';
import { ViewerElementContext } from '../host/context.js';
import { DropdownMenuItem, DropdownMenuSub, DropdownMenuSubContent, DropdownMenuSubTrigger } from '../primitives/dropdown-menu.jsx';
import { Toaster } from '../primitives/sonner.jsx';
import { useI18n } from '../i18n/index.js';
import { useViewerMobile } from '../file-viewer/responsive.js';
import { ExportContext, type ExportView } from './context.js';
import { exportChoices, type ExportChoice } from './formats.js';
import { useControlUsage } from '../usage/controls.js';

type Translate = ReturnType<typeof useI18n>['t'];
const message = (error: unknown) => error instanceof Error ? error.message : String(error);

/**
 * One export, as a browser download is: its toast says it is being prepared ("Preparing bracket.step…", spinning)
 * while the page writes it (the document's file read, then written by the view core); once written it is handed to the
 * browser (whose own downloads decide where it goes, and say so) as the page names it, and the toast goes that moment,
 * with no success toast of its own; or the toast is the one-line reason it was refused, kept until dismissed (a file
 * that could not be read because nothing answers says it needs CAD).
 */
async function runExport({ request, filename, service, downloads, t, signal }: {
  request: ExportRequest; filename: string; service: ExportService; downloads: DownloadPort; t(): Translate; signal: AbortSignal;
}) {
  const id = request.requestId;
  toast.loading(t()('export.preparing', { name: filename }), { id });
  try {
    const job = await service.create(request, signal);
    if (signal.aborted) return;
    downloads.save(service.fileUrl(job.id), filename);
    toast.dismiss(id);
  } catch (failure) {
    if (signal.aborted) return;
    const reason = isEngineUnreachable(failure) ? t()('live.needed') : message(failure);
    toast.error(reason || t()('export.failed'), { id, duration: Infinity, closeButton: true });
  }
}

const GUTTER = 16;
/**
 * A toast as small as a menu item: one line of the menu's text (`text-xs`, regular weight), its
 * padding, a 14px icon, and as wide as its text above Sonner's narrow-screen layout (a window up to
 * 600px, where Sonner spans its toasts across the screen). Sonner's own stylesheet is unlayered, so
 * each of these is `!important` to win over it; `primitives/sonner.jsx` stays shadcn's. A toast is at most
 * 30rem wide and its text wraps past that (a failure's line can be long); `richColors` tints an error,
 * a warning and a success in their colours, so a failed update reads as one.
 */
const TOAST_CLASSES = {
  toast: 'gap-1.5! px-2.5! py-1.5! text-xs! leading-(--cad-leading-xs)! min-[601px]:w-max! min-[601px]:max-w-[min(30rem,calc(100vw-2rem))]!',
  title: 'font-normal! leading-(--cad-leading-xs)! whitespace-normal! break-words!',
  icon: 'size-3.5! [&_svg]:size-3.5!',
};

/** Where the toasts start: under the viewer's navbar (its top where it has none), by the gutter. */
function useBelowNavbar(mobile: boolean) {
  const viewer = useContext(ViewerElementContext);
  const [top, setTop] = useState(GUTTER);
  useEffect(() => {
    const element = viewer?.current;
    if (!element) return;
    const measure = () => {
      const bar = element.querySelector('[data-viewer-navbar]');
      setTop(Math.round(bar ? bar.getBoundingClientRect().bottom : element.getBoundingClientRect().top) + GUTTER);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    const bar = element.querySelector('[data-viewer-navbar]');
    if (bar) observer.observe(bar);
    return () => observer.disconnect();
  }, [viewer, mobile]);
  return top;
}

/** The exports' toasts, at the view's top right under its navbar. Rendered inside the viewer, so it
 * reads the viewer's own width (`useViewerMobile`), its navbar and its host's colour scheme. */
function ExportToaster() {
  const { t } = useI18n();
  const top = useBelowNavbar(useViewerMobile());
  const offset = { top, right: GUTTER, left: GUTTER };
  return <Toaster position="top-right" offset={offset} mobileOffset={offset} richColors
    toastOptions={{ closeButtonAriaLabel: t('export.dismiss'), classNames: TOAST_CLASSES }} />;
}

/**
 * The ⋯ menu's Download files, on a shared file document's page alone (`ViewerHost.sharedFiles`): a link to the share's
 * zip of the file and its assets, which the service sends as an attachment, so the browser saves it and the page stays.
 */
export function SharedFilesItem({ url }: { url: string }) {
  const { t } = useI18n();
  const usage = useControlUsage();
  return <DropdownMenuItem asChild>
    <a href={url} download data-share-files="" onClick={() => usage.used('file_download_files')}>{t('file.downloadFiles')}</a>
  </DropdownMenuItem>;
}

/**
 * Export, for the document on screen: `menu`, a submenu of the formats the page writes it as (`exportChoices`, of
 * those its own exports make: `ExportView.exports`), which the view puts in the file's ⋯ menu
 * (`FileViewerProps.fileMenuItems`), and `overlay`, the exports' toasts. Both need the host's downloads; a document
 * with no exports of its own, or of a kind the page writes nothing of (a board, a schematic, a drawing), has no
 * Export: its ⋯ menu holds the file's other actions alone.
 */
export function ExportControls({ downloads, file, children }: {
  downloads?: DownloadPort; file: string;
  children(slots: { menu: ReactNode; overlay: ReactNode }): ReactNode;
}) {
  const { t } = useI18n();
  const [source, setSource] = useState<ExportView | null>(null);
  const translate = useRef(t); translate.current = t;
  const runs = useRef(new Set<AbortController>());
  useEffect(() => {
    const live = runs.current;
    return () => { for (const controller of live) controller.abort(); live.clear(); };
  }, []);
  const displayed = source?.file === file ? source : null;
  const jobs = displayed?.exports;
  // What the file on screen saves as, known from its kind and its exports' formats: the menu has nothing to wait for.
  const choices = displayed && jobs ? exportChoices(displayed).filter(choice => jobs.formats.includes(choice.format)) : [];
  const usage = useControlUsage();
  const begin = useCallback((choice: ExportChoice) => {
    if (!displayed || !jobs || !downloads) return;
    usage.used(`export_${choice.format}`);
    // The document as its code built it, at the revision on screen: never a selection or a pose.
    // The local viewer also runs on HTTP origins where randomUUID is unavailable.
    const requestId = Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');
    const request: ExportRequest = { requestId, source: { doc: displayed.doc, revision: displayed.revision }, format: choice.format };
    const stem = (displayed.name.split('::').pop() || 'model').replace(/\.[^.]+$/, '').replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_').slice(0, 100);
    const controller = new AbortController();
    runs.current.add(controller);
    void runExport({ request, filename: (stem || 'model') + choice.extension, service: jobs, downloads, t: () => translate.current,
      signal: controller.signal }).finally(() => { runs.current.delete(controller); });
  }, [displayed, jobs, downloads, usage]);
  const enabled = Boolean(downloads);
  const label = t('export.button');
  // The file menu's Export: a submenu of the formats, a choice closing the menu and starting that export.
  const menu = enabled && choices.length ? <DropdownMenuSub>
    <DropdownMenuSubTrigger data-export-menu="">{label}</DropdownMenuSubTrigger>
    <DropdownMenuSubContent aria-label={label}>
      {choices.map(choice => <DropdownMenuItem key={choice.format} onSelect={() => begin(choice)} data-export-format={choice.format}>{choice.label}</DropdownMenuItem>)}
    </DropdownMenuSubContent>
  </DropdownMenuSub> : null;
  // The toasts stay while the page does, so an export under way is heard from whatever is shown next.
  const overlay = enabled ? <ExportToaster /> : null;
  return <ExportContext.Provider value={enabled ? setSource : null}>{children({ menu, overlay })}</ExportContext.Provider>;
}
