import { useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { toast } from 'sonner';
import { ExportRequestError, exportPause, isEngineUnreachable, type CadDocumentExports, type ExportJob, type ExportRequest, type ExportService } from '@cad/core/client';
import type { DownloadPort, ExportRecord } from '../host/types.js';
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
// A refusal (4xx) is the export's answer; a dropped connection or a 5xx is asked again, once the job has begun.
const retryable = (error: unknown) => !(error instanceof ExportRequestError) || error.status >= 500;
const running = (job: ExportJob) => job.state === 'queued' || job.state === 'running' || job.state === 'cancelling';

const REFUSED = Symbol('refused');
/**
 * A job's states, as the engine's events say them where its service hears them (`follow`): ONE watch for the job's
 * whole run, its first event the state now, so nothing said before it began is missed; `next(job)` answers the first
 * state after `job` -- and, where the engine would not watch the job, asks its status route, which waits for a change.
 * A service that hears no events has none: its jobs are asked of their status route.
 */
function jobFeed(service: ExportService & Partial<Pick<CadDocumentExports, 'follow'>>, id: string) {
  if (!service.follow) return null;
  const heard: (ExportJob | typeof REFUSED)[] = [];
  let waiting: ((item: ExportJob | typeof REFUSED) => void) | null = null;
  const say = (item: ExportJob | typeof REFUSED) => { if (waiting) { const resolve = waiting; waiting = null; resolve(item); } else heard.push(item); };
  const stop = service.follow(id, say, () => say(REFUSED));
  let refused = false;
  return {
    async next(job: ExportJob, signal: AbortSignal): Promise<ExportJob> {
      for (;;) {
        if (refused) return service.status(job.id, job.sequence, signal);
        const item = heard.length ? heard.shift()! : await new Promise<ExportJob | typeof REFUSED>((resolve, reject) => {
          const abort = () => { waiting = null; reject(signal.reason); };
          if (signal.aborted) { abort(); return; }
          signal.addEventListener('abort', abort, { once: true });
          waiting = (value) => { signal.removeEventListener('abort', abort); resolve(value); };
        });
        if (item === REFUSED) { refused = true; continue; }
        if (item.sequence === job.sequence && running(item)) continue;
        return item;
      }
    },
    stop,
  };
}

/**
 * One export, as a browser download is: its toast says it is being prepared ("Preparing
 * bracket.step…", spinning) while the job is queued or running, and also while the connection is
 * down and asked again (an export the backend never answered at all is no job: its toast says at once that it needs
 * the backend); once the file is ready it is handed to the browser (whose own downloads
 * decide where it goes, and say so) and the toast goes that moment, with no success toast of its
 * own; or the toast is the engine's one-line reason, kept until dismissed. A request made from the menu learns
 * its session's epoch first and is kept with it (`onRequest`), so a reload reconnects to its job
 * by it, and a server restarted since refuses it rather than running it again.
 */
async function runExport({ record, service, downloads, t, signal, onRequest }: {
  record: ExportRecord; service: ExportService; downloads: DownloadPort; t(): Translate; signal: AbortSignal;
  onRequest(request: ExportRequest): void;
}) {
  const id = record.request.requestId;
  let request = record.request;
  // The page's name for the file while it is made (a queued job's is a placeholder); then the
  // ready job's, the one its Content-Disposition gives every browser.
  toast.loading(t()('export.preparing', { name: record.filename }), { id });
  const fail = (reason: string) => toast.error(reason || t()('export.failed'), { id, duration: Infinity, closeButton: true });
  let job: ExportJob | null = null;
  let feed: ReturnType<typeof jobFeed> = null;
  let failures = 0;
  try { for (;;) {
    try {
      if (!request.epoch) {
        request = { ...request, epoch: await service.epoch(signal) };
        if (signal.aborted) return;
        onRequest(request);
      }
      if (job && !feed) feed = jobFeed(service, job.id);
      job = job ? await (feed ? feed.next(job, signal) : service.status(job.id, job.sequence, signal)) : await service.create(request, signal);
      if (signal.aborted) return;
      failures = 0;
      if (running(job)) continue;
      const name = job.filename || record.filename;
      if (job.state === 'ready') {
        downloads.save(service.fileUrl(job.id), name);
        toast.dismiss(id);
      } else if (job.fetched) {
        // A request kept across a reload whose file the browser had already fetched whole.
        toast.dismiss(id);
      } else fail(job.error || job.stage);
      return;
    } catch (failure) {
      if (signal.aborted) return;
      if (!retryable(failure)) { fail(message(failure)); return; }
      // An export asked of a backend that does not answer never began: said at once, in the toast's one line, and not
      // asked again. One under way when it went is waited for (it may be running still), as below.
      if (!job && isEngineUnreachable(failure)) { fail(t()('live.needed')); return; }
      // The toast keeps spinning: the job may still be running, and the poll resumes on its own.
      await exportPause(Math.min(1000 * 2 ** failures++, 10000), signal);
    }
  } } finally {
    feed?.stop();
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
 * Export, for the document on screen: `menu`, a submenu of the formats its kind writes, which the
 * view puts in the file's ⋯ menu (`FileViewerProps.fileMenuItems`), and `overlay`, the exports'
 * toasts. Both need the host's downloads, and the document's own exports (`ExportView.exports`) or
 * else the client's (`service`); neither is there without them. An export kept across a reload is
 * picked up by the client's service, whose job family every document's export shares.
 */
export function ExportControls({ service, downloads, file, children }: {
  service?: ExportService; downloads?: DownloadPort; file: string;
  children(slots: { menu: ReactNode; overlay: ReactNode }): ReactNode;
}) {
  const { t } = useI18n();
  const [source, setSource] = useState<ExportView | null>(null);
  const translate = useRef(t); translate.current = t;
  // The exports still under way, kept in the tab so that a reload picks each up again; one leaves
  // as its file is handed over or it fails.
  const pending = useRef(new Map<string, ExportRecord>());
  const runs = useRef(new Set<AbortController>());
  const keep = useCallback(() => { downloads?.remember?.([...pending.current.values()]); }, [downloads]);
  const start = useCallback((record: ExportRecord, jobs: ExportService | undefined = service) => {
    if (!jobs || !downloads) return;
    const controller = new AbortController();
    runs.current.add(controller);
    pending.current.set(record.request.requestId, record);
    keep();
    void runExport({ record, service: jobs, downloads, t: () => translate.current, signal: controller.signal,
      onRequest: request => { pending.current.set(request.requestId, { ...record, request }); keep(); } })
      .catch(() => {})
      .finally(() => {
        runs.current.delete(controller);
        if (controller.signal.aborted) return;
        pending.current.delete(record.request.requestId);
        keep();
      });
  }, [service, downloads, keep]);
  useEffect(() => {
    for (const record of downloads?.restore?.() || []) start(record);
    const live = runs.current;
    return () => { for (const controller of live) controller.abort(); live.clear(); };
  }, [downloads, start]);
  const displayed = source?.file === file ? source : null;
  // The document's own exports where it has them, else the host's.
  const jobs = displayed?.exports ?? service;
  // What the file on screen saves as, known from its kind: the menu has nothing to wait for.
  // A service that makes only some formats (a document's, a page's own with no engine) says which: no other is offered.
  const made = jobs?.formats;
  const choices = displayed && jobs ? exportChoices(displayed).filter(choice => !made || made.includes(choice.format)) : [];
  const usage = useControlUsage();
  const begin = (choice: ExportChoice) => {
    if (!displayed) return;
    usage.used(choice.control || `export_${choice.format}`);
    // The document as its code built it, at the revision on screen: never a selection or a pose.
    // The local viewer also runs on HTTP origins where randomUUID is unavailable.
    const requestId = Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');
    const request: ExportRequest = { requestId, epoch: '', source: { doc: displayed.doc, revision: displayed.revision }, format: choice.format };
    const stem = (displayed.name.split('::').pop() || 'model').replace(/\.[^.]+$/, '').replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_').slice(0, 100);
    start({ request, filename: (stem || 'model') + choice.extension }, jobs);
  };
  const enabled = Boolean(downloads);
  const label = t('export.button');
  // The file menu's Export: a submenu of the formats, a choice closing the menu and starting that export.
  const menu = enabled && jobs && choices.length ? <DropdownMenuSub>
    <DropdownMenuSubTrigger data-export-menu="">{label}</DropdownMenuSubTrigger>
    <DropdownMenuSubContent aria-label={label}>
      {choices.map(choice => <DropdownMenuItem key={choice.format} onSelect={() => begin(choice)} data-export-format={choice.format}>{choice.labelKey ? t(choice.labelKey as Parameters<typeof t>[0]) : choice.label}</DropdownMenuItem>)}
    </DropdownMenuSubContent>
  </DropdownMenuSub> : null;
  const overlay = enabled && (service || displayed?.exports) ? <ExportToaster /> : null;
  return <ExportContext.Provider value={enabled ? setSource : null}>{children({ menu, overlay })}</ExportContext.Provider>;
}
