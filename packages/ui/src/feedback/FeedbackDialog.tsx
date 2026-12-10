import { useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import type { ChangeEvent, ClipboardEvent as ReactClipboardEvent, ComponentType, DragEvent, FormEvent, KeyboardEvent, ReactNode, RefObject } from "react";
import { Camera, Check, Copy, ImagePlus, Plus, X } from "lucide-react";
import type { CadFeedbackAlert, CadFeedbackError, CadFeedbackReport } from "@cad/core/client";

import { Button } from "../primitives/button.jsx";
import { Checkbox as CheckboxJsx } from "../primitives/checkbox.jsx";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../primitives/dialog.jsx";
import { Input } from "../primitives/input.jsx";
import { ScrollArea as ScrollAreaJsx } from "../primitives/scroll-area.jsx";
import { SegmentedControl } from "../primitives/segmented-control.jsx";
import { Spinner } from "../primitives/spinner.js";
import { Textarea } from "../primitives/textarea.jsx";
import { useI18n } from "../i18n/index.js";
import { cn } from "../lib/utils.js";
import { ViewerHostContext } from "../host/context.js";
import type { FeedbackPort } from "../host/types.js";
import { MAX_SCREENSHOTS, SCREENSHOT_TYPES, ScreenshotRefused, ViewCaptureContext, remadeScreenshot, screenshotData } from "./screenshots.js";
import type { Screenshot } from "./screenshots.js";
import { takePageShot } from "./pageShot.js";
import type { PageShot } from "./pageShot.js";
import { ScreenshotEditor } from "./ScreenshotEditor.js";

// The two plain-JS primitives this file uses with props their inferred types miss.
const ScrollArea = ScrollAreaJsx as ComponentType<{ className?: string; viewportClassName?: string; children?: ReactNode }>;
const Checkbox = CheckboxJsx as unknown as ComponentType<{ id: string; checked: boolean; disabled?: boolean; onCheckedChange(checked: boolean | "indeterminate"): void }>;

export type FeedbackKind = CadFeedbackReport["kind"];
/**
 * Where the dialog was opened from: an error's Report bug names `bug` and hands its card (`alertReport`); Settings,
 * nothing. `shot`: the page's picture, taken as the dialog was asked for (`useFeedbackShot`), before it covered the page.
 */
export interface FeedbackRequest { kind?: FeedbackKind; alert?: CadFeedbackAlert | null; shot?: PageShot | null }

// How long an opening waits for the page to be read before the dialog covers it: the dialog leaves itself out of the
// picture, so one opened sooner only shows a spinner a moment longer.
const SHOT_WAIT_MS = 300;

/**
 * What each way into the dialog calls before it opens it: a picture of the page as the person sees it (`takePageShot`,
 * the view's own capture put in where there is one), resolved once the page has been read, so the dialog opens on top
 * of a picture already taken; it is drawn while the dialog opens. `given`: the view's capture where the caller knows
 * better than the nearest `ViewCaptureContext` (an alert card over a file that did not open has none).
 */
export function useFeedbackShot(given?: (() => Promise<Blob>) | null) {
  const near = useContext(ViewCaptureContext);
  const view = given === undefined ? near : given;
  return useCallback(async () => {
    let shot: PageShot;
    try { shot = takePageShot({ view }); } catch { return null; }
    shot.picture.catch(() => {});
    await Promise.race([shot.taken, new Promise(resolve => setTimeout(resolve, SHOT_WAIT_MS))]);
    return shot;
  }, [view]);
}

const KINDS: readonly FeedbackKind[] = ["bug", "idea", "other"];
/** The most a message holds: the API's limit. Its count shows from `COUNT_FROM` on. */
export const MESSAGE_MAX = 5000;
const COUNT_FROM = 4500;
const EMAIL_MAX = 254;
// An address as a person types one: something, an @, a domain with a dot. The API checks it no further.
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/u;
/** How long a copy's tick shows: the alert card's. */
const COPIED_MS = 1600;

// What the person wrote and chose, kept for the page's session: a dialog closed unsent opens on it again, wherever
// it is opened from; a report sent forgets it.
interface Draft { kind: FeedbackKind | null; message: string; email: string; diagnostics: boolean; screenshots: readonly Screenshot[] }
const EMPTY: Draft = Object.freeze({ kind: null, message: "", email: "", diagnostics: true, screenshots: Object.freeze([]) });
let draft: Draft = EMPTY;
/** The draft forgotten, as a report that was sent forgets it. */
export function forgetFeedbackDraft() { draft = EMPTY; }

// What the host's sender adds to a report (`FeedbackPort.context`), asked once a page.
type Added = Awaited<ReturnType<NonNullable<FeedbackPort["context"]>>>;
const added = new WeakMap<FeedbackPort, Promise<Added | null>>();
function addedBy(port: FeedbackPort): Promise<Added | null> {
  let read = added.get(port);
  if (!read) {
    read = Promise.resolve().then(() => port.context?.() ?? null).catch(() => { added.delete(port); return null; });
    added.set(port, read);
  }
  return read;
}

/** The reference a person quotes: the report's id, its first 8 hex digits upper-cased. */
export function feedbackReference(id: string) {
  return id.replace(/[^0-9a-f]/giu, "").slice(0, 8).toUpperCase();
}

/**
 * Send feedback (`docs/viewer-ux.md`, "Feedback"): the stock Dialog, which sends the person's report through the
 * host (`ViewerHost.feedback`), opened by Settings' About's Send feedback and by an alert card's Report bug, each
 * mounting it beside its trigger as Settings is beside the cog, and by the navbar's Feedback. Its type (Bug, Idea,
 * Other), what happened or what they would like (up to 5000 characters: required, but where a bug carries its error
 * card, which is then the report), an email only for a reply, up to three screenshots: the page's, taken as the dialog
 * was opened (`request.shot`, `useFeedbackShot`), which a bug sends and an idea offers, and their own (added from a
 * file, pasted or dropped on the dialog), each marked up and cropped with a press on it (`ScreenshotEditor`),
 * and whether diagnostics go with it: the version, platform, agent app and language, and a bug's error card, each
 * shown under What's sent before it goes. Send (⌘/Ctrl+Enter too) waits for the report's reference, which it then
 * shows; a refusal is said in the dialog, with what was written kept. What is written and added is kept for the page's
 * session until it is sent, however the dialog closes. `request`: where it was opened from (an error's card opens it
 * on Bug, with the card).
 */
export function FeedbackDialog({ open, onOpenChange, request }: { open: boolean; onOpenChange(open: boolean): void; request?: FeedbackRequest }) {
  const host = useContext(ViewerHostContext);
  const port = host?.feedback;
  return <Dialog open={open && Boolean(port)} onOpenChange={onOpenChange}>
    {open && port ? <FeedbackCard port={port} request={request ?? {}} onClose={() => onOpenChange(false)} /> : null}
  </Dialog>;
}

type Phase = { state: "writing" } | { state: "sending" } | { state: "sent"; reference: string };
// The page's picture: being drawn, drawn (and made afresh, as an added one is), or not to be had.
type Page = { state: "taking" } | { state: "ready"; shot: Screenshot } | { state: "failed" } | null;

function FeedbackCard({ port, request, onClose }: { port: FeedbackPort; request: FeedbackRequest; onClose(): void }) {
  const { t, locale } = useI18n();
  const host = useContext(ViewerHostContext);
  const capture = useContext(ViewCaptureContext);
  const ids = useId();
  const [kind, setKind] = useState<FeedbackKind>(request.kind ?? draft.kind ?? "other");
  const [message, setMessage] = useState(draft.message);
  const [email, setEmail] = useState(draft.email);
  const [diagnostics, setDiagnostics] = useState(draft.diagnostics);
  const [screenshots, setScreenshots] = useState<readonly Screenshot[]>(draft.screenshots);
  const [phase, setPhase] = useState<Phase>({ state: "writing" });
  const [failure, setFailure] = useState("");
  const [emailChecked, setEmailChecked] = useState(false);
  const [context, setContext] = useState<Added | null>(null);
  // Screenshots being made, what was said of the last one not added, a drag over it.
  const [making, setMaking] = useState(0);
  const [shotNote, setShotNote] = useState("");
  const [dragging, setDragging] = useState(false);
  // The page's picture, and whether it goes: a bug's does, an idea's or another's does not, unless the person chose.
  const [page, setPage] = useState<Page>(request.shot ? { state: "taking" } : null);
  const [pageChosen, setPageChosen] = useState<boolean | null>(null);
  // The screenshot being marked up: the page's, or an added one by its place.
  const [editing, setEditing] = useState<"page" | number | null>(null);
  const taking = useRef(0);
  const messageRef = useRef<HTMLTextAreaElement | null>(null);
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const pickerRef = useRef<HTMLInputElement | null>(null);
  const attached = page?.state === "ready" && (pageChosen ?? kind === "bug");
  // How many screenshots there are and are being made, read by an add that resolves later.
  const room = useRef({ held: screenshots.length, making: 0 });
  room.current.held = screenshots.length + (attached ? 1 : 0);
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);
  useEffect(() => { void addedBy(port).then(found => { if (mounted.current) setContext(found); }); }, [port]);
  // The page's picture, as it comes: the one taken as the dialog opened, then a retake's.
  const receive = useCallback((shot: PageShot | null | undefined) => {
    if (!shot) return;
    const turn = ++taking.current;
    setPage({ state: "taking" });
    shot.picture.then(remadeScreenshot).then(made => {
      if (mounted.current && turn === taking.current) setPage({ state: "ready", shot: made });
    }, () => { if (mounted.current && turn === taking.current) setPage({ state: "failed" }); });
  }, []);
  useEffect(() => { receive(request.shot); }, [receive, request.shot]);
  // Every change is kept, until the report is sent.
  useEffect(() => {
    if (phase.state !== "sent") draft = { kind, message, email, diagnostics, screenshots };
  }, [kind, message, email, diagnostics, screenshots, phase.state]);
  useEffect(() => { if (phase.state === "sent") closeRef.current?.focus(); }, [phase.state]);

  const written = message.trim();
  const address = email.trim();
  const emailWrong = address !== "" && (address.length > EMAIL_MAX || !EMAIL.test(address));
  const sending = phase.state === "sending";
  // What goes with it, as the person sees it under What's sent: the sender's own, the page's language and a bug's card.
  const alert = kind === "bug" ? request.alert ?? null : null;
  // A bug that carries its error card is reported by the card: the message is then theirs to add, or not.
  const carried = Boolean(alert) && diagnostics;
  const canSend = (written !== "" || carried) && !sending && making === 0;
  const environment = host?.environment;
  const shown = {
    version: context?.version || host?.links?.version || "",
    platform: context?.platform || environment?.platform || "",
    app: context?.app || "",
    language: locale,
  };

  // Images added -- picked, pasted, dropped or the view's -- each made afresh (`remadeScreenshot`), up to three.
  const add = async (images: Blob[]) => {
    if (!images.length || sending) return;
    const free = MAX_SCREENSHOTS - room.current.held - room.current.making;
    const taken = images.slice(0, Math.max(0, free));
    setShotNote(images.length > taken.length ? t("feedback.screenshots.tooMany", { max: MAX_SCREENSHOTS }) : "");
    if (!taken.length) return;
    room.current.making += taken.length;
    setMaking(count => count + taken.length);
    for (const image of taken) {
      try {
        const shot = await remadeScreenshot(image);
        if (mounted.current) setScreenshots(held => [...held, shot].slice(0, MAX_SCREENSHOTS));
      } catch (error) {
        const reason = error instanceof ScreenshotRefused ? error.reason : "unreadable";
        if (mounted.current) setShotNote(t(`feedback.screenshots.${reason === "type" ? "wrongType" : reason === "large" ? "tooLarge" : "unreadable"}`));
      } finally {
        room.current.making -= 1;
        if (mounted.current) setMaking(count => count - 1);
      }
    }
  };
  const remove = (index: number) => { setShotNote(""); setScreenshots(held => held.filter((_, at) => at !== index)); };
  // The page again, as it is under the dialog (the dialog itself is left out of it), which then goes.
  const retake = () => {
    if (sending || page?.state === "taking") return;
    setShotNote("");
    setPageChosen(true);
    let shot: PageShot | null = null;
    try { shot = takePageShot({ view: capture }); } catch { setPage({ state: "failed" }); return; }
    receive(shot);
  };
  // A screenshot marked up and cropped (`ScreenshotEditor`) takes its place, made afresh as an added one is.
  const edited = async (which: "page" | number, image: Blob) => {
    setEditing(null);
    try {
      const shot = await remadeScreenshot(image);
      if (!mounted.current) return;
      if (which === "page") setPage({ state: "ready", shot });
      else setScreenshots(held => held.map((old, at) => (at === which ? shot : old)));
    } catch (error) {
      const reason = error instanceof ScreenshotRefused ? error.reason : "unreadable";
      if (mounted.current) setShotNote(t(`feedback.screenshots.${reason === "large" ? "tooLarge" : "unreadable"}`));
    }
  };
  // A pasted image is added; a paste of text into a field is the field's.
  const onPaste = (event: ReactClipboardEvent) => {
    const data = event.clipboardData;
    const images = [...(data?.files ?? [])].filter(file => file.type.startsWith("image/"));
    if (!images.length) return;
    const target = event.target as HTMLElement;
    if (data.types.includes("text/plain") && target.closest?.("textarea, input")) return;
    event.preventDefault();
    void add(images);
  };
  const dragged = (event: DragEvent) => event.dataTransfer?.types?.includes("Files");
  const onDragOver = (event: DragEvent) => {
    if (!dragged(event) || sending) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    setDragging(true);
  };
  const onDrop = (event: DragEvent) => {
    setDragging(false);
    if (!dragged(event)) return;
    event.preventDefault();
    void add([...event.dataTransfer.files]);
  };

  const send = async () => {
    if (!canSend) return;
    setEmailChecked(true);
    if (emailWrong) return;
    setFailure("");
    setPhase({ state: "sending" });
    try {
      const shots = await Promise.all([...(attached && page?.state === "ready" ? [page.shot] : []), ...screenshots].map(screenshotData));
      const report: CadFeedbackReport = { kind, ...(written ? { message: written } : {}), include_context: diagnostics,
        ...(address ? { email: address } : {}), ...(diagnostics ? { language: locale } : {}), ...(diagnostics && alert ? { alert } : {}),
        ...(shots.length ? { screenshots: shots } : {}) };
      const { id } = await port.send(report);
      forgetFeedbackDraft();
      if (mounted.current) setPhase({ state: "sent", reference: feedbackReference(id) });
    } catch (error) {
      if (!mounted.current) return;
      setFailure(failureWords(error as Partial<CadFeedbackError>, t));
      setPhase({ state: "writing" });
    }
  };
  const onSubmit = (event: FormEvent) => { event.preventDefault(); void send(); };
  // ⌘Enter (Ctrl+Enter) sends from anywhere in the form, the message's field included.
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey) || event.nativeEvent.isComposing) return;
    event.preventDefault();
    void send();
  };
  const full = room.current.held + making >= MAX_SCREENSHOTS;
  const editedShot = editing === "page" ? (page?.state === "ready" ? page.shot : null) : editing === null ? null : screenshots[editing] ?? null;

  return <DialogContent className={cn("flex max-h-[calc(100dvh-2rem)] flex-col gap-0 p-0 motion-reduce:data-[state=closed]:animate-none motion-reduce:data-[state=open]:animate-none",
    dragging && "ring-2 ring-ring", editedShot && "max-w-[min(48rem,calc(100%-2rem))]")}
    onEscapeKeyDown={event => { if (editedShot) { event.preventDefault(); setEditing(null); } }}
    data-feedback-dialog="" data-escape-owner="" aria-describedby={`${ids}-about`}
    onOpenAutoFocus={event => { event.preventDefault(); messageRef.current?.focus(); }}
    onPaste={phase.state === "sent" ? undefined : onPaste} onDragOver={onDragOver} onDragLeave={event => { if (event.currentTarget === event.target) setDragging(false); }}
    onDrop={phase.state === "sent" ? undefined : onDrop}>
    {phase.state === "sent"
      ? <Sent reference={phase.reference} onClose={onClose} closeRef={closeRef} describedId={`${ids}-about`} />
      : editedShot ? <ScreenshotEditor image={editedShot.blob} onCancel={() => setEditing(null)} onDone={image => { void edited(editing!, image); }} />
      : <form noValidate onSubmit={onSubmit} onKeyDown={onKeyDown} aria-busy={sending} className="flex min-h-0 flex-col" data-feedback-form="">
        <DialogHeader className="px-6 pt-6 pb-4">
          <DialogTitle>{t("feedback.title")}</DialogTitle>
          <DialogDescription id={`${ids}-about`}>{t("feedback.description")}</DialogDescription>
        </DialogHeader>
        <ScrollArea className="min-h-0 flex-1" viewportClassName="px-6 py-1">
          <div className="flex flex-col gap-4 pb-1">
            <SegmentedControl value={kind} label={t("feedback.kind")} className="self-start"
              options={KINDS.map(value => ({ value, label: t(`feedback.kind.${value}`) }))} onChange={value => setKind(value as FeedbackKind)} />
            <Field id={`${ids}-message`} label={carried ? t("feedback.message.optional") : t(`feedback.message.${kind}`)}
              after={message.length >= COUNT_FROM ? <span className="text-tiny text-muted-foreground tabular-nums" aria-live="polite" data-feedback-count="">
                {t("feedback.count", { count: message.length, max: MESSAGE_MAX })}</span> : null}>
              <Textarea ref={messageRef} id={`${ids}-message`} value={message} rows={5} maxLength={MESSAGE_MAX} required={!carried}
                aria-required={!carried} placeholder={carried ? t("feedback.message.placeholder") : undefined}
                readOnly={sending} onChange={(event: ChangeEvent<HTMLTextAreaElement>) => setMessage(event.target.value)} className="min-h-28" data-feedback-message="" />
            </Field>
            <Field id={`${ids}-email`} label={t("feedback.email")} hint={emailChecked && emailWrong ? undefined : t("feedback.emailHint")}
              error={emailChecked && emailWrong ? t("feedback.emailWrong") : undefined}>
              <Input id={`${ids}-email`} type="email" autoComplete="email" inputMode="email" value={email} maxLength={EMAIL_MAX} readOnly={sending}
                aria-invalid={emailChecked && emailWrong ? true : undefined} aria-describedby={`${ids}-email-hint`}
                onChange={(event: ChangeEvent<HTMLInputElement>) => setEmail(event.target.value)} className="h-control text-ui" data-feedback-email="" />
            </Field>
            <div className="flex flex-col gap-1.5" role="group" aria-labelledby={`${ids}-shots`} data-feedback-screenshots="">
              <span id={`${ids}-shots`} className="font-normal text-muted-foreground" data-field-label="">{t("feedback.screenshots")}</span>
              {page || screenshots.length || making ? <ul className="flex flex-wrap gap-2" data-feedback-thumbnails="">
                {page?.state === "taking" ? <li className="grid h-16 w-24 place-items-center rounded-md border bg-muted" data-feedback-page="taking">
                  <Spinner className="text-muted-foreground" aria-label={t("feedback.screenshots.taking")} /></li> : null}
                {page?.state === "ready" && attached ? <Thumbnail shot={page.shot} label={t("feedback.screenshots.page")} disabled={sending}
                  onEdit={() => setEditing("page")} onRemove={() => { setShotNote(""); setPageChosen(false); }} page /> : null}
                {page?.state === "ready" && !attached ? <li data-feedback-page="left-out">
                  <button type="button" disabled={full || sending} onClick={() => setPageChosen(true)} data-feedback-include-page=""
                    className="group/include flex items-center gap-2 rounded-md text-left text-xs text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/45 disabled:pointer-events-none disabled:opacity-50">
                    <span className="relative grid h-16 w-24 shrink-0 place-items-center overflow-hidden rounded-md border border-dashed bg-muted">
                      <PageImage shot={page.shot} className="absolute inset-0 size-full object-cover opacity-40" />
                      <span className="relative grid size-6 place-items-center rounded-full bg-background shadow-xs"><Plus className="size-3.5" aria-hidden="true" /></span>
                    </span>
                    <span className="max-w-36">{t("feedback.screenshots.include")}</span>
                  </button>
                </li> : null}
                {screenshots.map((shot, index) => <Thumbnail key={index} shot={shot} label={t("feedback.screenshots.alt", { number: index + 1 + (attached ? 1 : 0) })}
                  disabled={sending} onEdit={() => setEditing(index)} onRemove={() => remove(index)} />)}
                {Array.from({ length: making }, (_, index) => <li key={`making-${index}`} className="grid h-16 w-24 place-items-center rounded-md border bg-muted" data-feedback-making="">
                  <Spinner className="text-muted-foreground" /></li>)}
              </ul> : null}
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="outline" size="control" disabled={full || sending} onClick={() => pickerRef.current?.click()} data-feedback-add="">
                  <ImagePlus aria-hidden="true" />{t("feedback.screenshots.add")}
                </Button>
                <Button type="button" variant="outline" size="control" disabled={sending || page?.state === "taking" || (full && !attached)} onClick={retake} data-feedback-retake="">
                  <Camera aria-hidden="true" />{t("feedback.screenshots.retake")}
                </Button>
                {/* The picker: on a phone, its photos. */}
                <input ref={pickerRef} type="file" accept={SCREENSHOT_TYPES.join(",")} multiple hidden tabIndex={-1} aria-hidden="true"
                  onChange={event => { const files = [...(event.target.files ?? [])]; event.target.value = ""; void add(files); }} data-feedback-picker="" />
              </div>
              <p className={cn("text-xs", shotNote || page?.state === "failed" ? "text-destructive" : "text-muted-foreground")} role={shotNote || page?.state === "failed" ? "alert" : undefined} data-feedback-shot-note="">
                {shotNote || (page?.state === "failed" ? t("feedback.screenshots.pageFailed") : t("feedback.screenshots.hint"))}</p>
            </div>
            <Diagnostics on={diagnostics} onChange={setDiagnostics} shown={shown} alert={alert} screenshots={screenshots.length + (attached ? 1 : 0)} disabled={sending} />
            {failure ? <p role="alert" className="text-xs text-destructive" data-feedback-failure="">{failure}</p> : null}
          </div>
        </ScrollArea>
        <DialogFooter className="px-6 pt-4 pb-6">
          <Button type="button" variant="ghost" size="sm" onClick={onClose}>{t("feedback.cancel")}</Button>
          <Button type="submit" size="sm" disabled={!canSend} data-feedback-send="">
            {sending ? <><Spinner aria-hidden="true" role={undefined} aria-label={undefined} />{t("feedback.sending")}</> : t("feedback.send")}
          </Button>
        </DialogFooter>
      </form>}
  </DialogContent>;
}

/** What the person is told of a report not taken, in their words: offline, too many, or the status it was refused with. */
function failureWords(error: Partial<CadFeedbackError>, t: (key: string, params?: Record<string, unknown>) => string) {
  const status = Number(error?.status) || 0;
  const offline = typeof navigator !== "undefined" && navigator.onLine === false;
  if (offline || status === 0 || (status === 502 && error?.error === "unreachable")) return t("feedback.failed.offline");
  if (status === 429) return t("feedback.failed.busy");
  return t("feedback.failed.status", { status });
}

/** A field: its label (muted, as every control's), the control, then its hint or what is wrong with it. */
function Field({ id, label, hint, error, after, children }: { id: string; label: string; hint?: string; error?: string; after?: ReactNode; children: ReactNode }) {
  return <div className="flex flex-col gap-1.5">
    <div className="flex items-baseline justify-between gap-2">
      <label htmlFor={id} className="font-normal text-muted-foreground" data-field-label="">{label}</label>
      {after}
    </div>
    {children}
    {hint || error ? <p id={`${id}-hint`} className={cn("text-xs", error ? "text-destructive" : "text-muted-foreground")}>{error || hint}</p> : null}
  </div>;
}

/** A screenshot's picture, by an object URL that goes with it. */
function PageImage({ shot, className, alt = "" }: { shot: Screenshot; className?: string; alt?: string }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    const made = URL.createObjectURL(shot.blob);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [shot.blob]);
  return url ? <img src={url} alt={alt} className={className} draggable={false} /> : null;
}

/**
 * One screenshot that goes: its picture, a press on which opens it to be marked up (`ScreenshotEditor`), and its Remove
 * in the corner. `page`: the page's own, first.
 */
function Thumbnail({ shot, label, disabled, onEdit, onRemove, page = false }: { shot: Screenshot; label: string; disabled: boolean; onEdit(): void; onRemove(): void; page?: boolean }) {
  const { t } = useI18n();
  return <li className="relative h-16 w-24 overflow-hidden rounded-md border bg-muted" data-feedback-thumbnail="" data-feedback-page={page ? "attached" : undefined}>
    <button type="button" disabled={disabled} onClick={onEdit} aria-label={t("feedback.screenshots.edit", { name: label })}
      className="block size-full outline-none focus-visible:ring-2 focus-visible:ring-ring/45 focus-visible:ring-inset" data-feedback-edit="">
      <PageImage shot={shot} alt={label} className="size-full object-cover" />
    </button>
    {/* A small mark in the corner, a phone's 36px to press round it (`.cad-hit`, which positions the button itself:
        its wrapper places it). */}
    <span className="absolute top-0.5 right-0.5">
      <Button type="button" variant="secondary" size="icon-xs" disabled={disabled} onClick={onRemove} aria-label={t("feedback.screenshots.remove", { name: label })}
        className="cad-hit size-5 rounded-full bg-background/90 shadow-xs hover:bg-background" data-feedback-remove="">
        <X aria-hidden="true" />
      </Button>
    </span>
  </li>;
}

/**
 * Include diagnostics, and What's sent with them: each value as it will go, so the person reads it before they send.
 * Off, only what they wrote and added goes (and where it comes from: the browser viewer or the CAD app). Screenshots
 * are theirs, and go whatever it says.
 */
function Diagnostics({ on, onChange, shown, alert, screenshots, disabled }: { on: boolean; onChange(on: boolean): void; disabled: boolean;
  shown: { version: string; platform: string; app: string; language: string }; alert: CadFeedbackAlert | null; screenshots: number }) {
  const { t } = useI18n();
  const id = useId();
  const rows: [string, string][] = on ? [["version", shown.version], ["platform", shown.platform], ["app", shown.app], ["language", shown.language]] : [];
  const error: [string, string | undefined][] = on && alert ? [["title", alert.title], ["message", alert.message], ["reason", alert.reason], ["file", alert.file]] : [];
  return <div className="flex flex-col gap-1.5" data-feedback-diagnostics="">
    <div className="flex items-center gap-2">
      <Checkbox id={id} checked={on} disabled={disabled} onCheckedChange={checked => onChange(checked === true)} data-feedback-include="" />
      <label htmlFor={id} className="text-foreground">{t("feedback.diagnostics")}</label>
    </div>
    <details className="text-xs text-muted-foreground" data-feedback-whats-sent="">
      <summary className="w-fit cursor-pointer rounded-sm text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">{t("feedback.whatsSent")}</summary>
      {on ? null : <p className="mt-1.5" data-feedback-sent="nothing">{t("feedback.sent.nothing")}</p>}
      {rows.length || screenshots ? <dl className="mt-1.5 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-1">
        {screenshots ? <Fact label={t("feedback.screenshots")} name="screenshots"
          value={screenshots === 1 ? t("feedback.sent.screenshots.one") : t("feedback.sent.screenshots.other", { count: screenshots })} /> : null}
        {rows.filter(([, value]) => value).map(([key, value]) => <Fact key={key} label={t(`feedback.sent.${key}`)} value={value} name={key} />)}
        {error.filter(([, value]) => value).map(([key, value]) => <Fact key={`error-${key}`} label={t(`feedback.sent.error.${key}`)} value={value!} name={`error-${key}`} />)}
        {on && alert?.details ? <>
          <dt>{t("feedback.sent.error.details")}</dt>
          <dd className="min-w-0"><ScrollArea className="max-h-32 rounded-sm bg-muted">
            <pre className="whitespace-pre-wrap break-words px-2 py-1.5 font-mono text-xs text-foreground select-text" data-feedback-sent="error-details">{alert.details}</pre>
          </ScrollArea></dd>
        </> : null}
      </dl> : null}
    </details>
  </div>;
}

function Fact({ label, value, name }: { label: string; value: string; name: string }) {
  return <>
    <dt>{label}</dt>
    <dd className="min-w-0 break-words text-foreground" data-feedback-sent={name}>{value}</dd>
  </>;
}

/** Sent: thanks, and the reference to quote, with Copy where the host has a clipboard; Close. */
function Sent({ reference, onClose, closeRef, describedId }: { reference: string; onClose(): void; closeRef: RefObject<HTMLButtonElement | null>; describedId: string }) {
  const { t } = useI18n();
  const host = useContext(ViewerHostContext);
  const clipboard = host?.clipboard;
  const [copied, setCopied] = useState(false);
  const tick = useRef(0);
  useEffect(() => () => clearTimeout(tick.current), []);
  const copy = () => {
    clearTimeout(tick.current);
    void Promise.resolve().then(() => clipboard!.writeText(reference)).then(() => {
      setCopied(true);
      tick.current = window.setTimeout(() => setCopied(false), COPIED_MS);
    }, () => {});
  };
  return <div className="flex flex-col gap-4 p-6" data-feedback-sent-state="">
    <DialogHeader>
      <DialogTitle>{t("feedback.sentTitle")}</DialogTitle>
      <DialogDescription id={describedId}>{t("feedback.thanks", { reference })}</DialogDescription>
    </DialogHeader>
    <DialogFooter>
      {typeof clipboard?.writeText === "function" ? <Button type="button" variant="ghost" size="sm" onClick={copy} data-feedback-copy="">
        {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}{copied ? t("alert.copied") : t("feedback.copyReference")}
      </Button> : null}
      <Button ref={closeRef} type="button" size="sm" onClick={onClose}>{t("feedback.close")}</Button>
    </DialogFooter>
  </div>;
}
