import type { CadDocument, CadDocumentBuild, CadDocuments } from '@cad/core/client';

/**
 * What a reader is given beside the document (`DocumentReader`): what was read before and is still held -- the value
 * on screen, and, for a preview, the preview drawn before it -- whose work it may reuse but never releases, and the
 * documents those were read from, in the same order (`previousDocuments`: a reader of several files compares each
 * file's `version` and reads again only what moved); the signal that ends the read (Stop, a newer version, the view
 * closed); its progress, which the load shows before the first value; whether the document runs near this device's
 * memory; and whether it is a preview drawn over its document (read with the document's word on what it holds, not
 * its own). The bytes `document.read` answers are lent: a reader never writes them, and copies them before it hands
 * them to a Worker.
 */
export interface DocumentReadContext<T> {
  previous: readonly T[];
  previousDocuments: readonly CadDocument[];
  signal: AbortSignal;
  onProgress(progress: Record<string, unknown>): void;
  nearMemory(near: boolean): void;
  preview?: boolean;
}

/**
 * ONE reader per document type: what a renderer draws, made of a `CadDocument`'s files (`document.read(name)`) and
 * nothing else of its backend. It never knows where the document came from; it may reuse `previous`'s work; it
 * throws what it cannot read (a refusal of the bytes themselves carries a `view-core-*` code: `finalForBytes`).
 */
export type DocumentReader<T> = (document: CadDocument, context: DocumentReadContext<T>) => Promise<T>;

/**
 * What `useDocument`'s `adopt` is handed with a value going on screen: `fail(error)`, the value broke after it was
 * drawn (faulted until Retry); `moved()`, a read the value made since found its file moved or gone (open and read again).
 */
export interface DocumentAdoptActions { fail(error: unknown): void; moved(): void }

/** What `useDocument` takes. */
export interface DocumentOptions<T> {
  documents: CadDocuments | null | undefined;
  /** The file's path or id, as the viewer names it. */
  file: string;
  read: DocumentReader<T>;
  /** A value let go: replaced (once its replacement is drawn), or the view gone. */
  release?: (value: T) => void;
  /** A value going on screen: what to undo when it leaves. */
  adopt?: ((value: T, document: CadDocument, actions: DocumentAdoptActions) => (() => void) | void) | null;
  /** A document drawn in the document's place (a model at other values), or null. */
  preview?: CadDocument | null;
  /** The loading line before the reader says anything. */
  opening?: Record<string, unknown> | null;
  /** The document is not there: the host is asked to reload (`useWorkspaceDocument`'s `reopen`). */
  onGone?: (() => void) | null;
  /** A value the family already holds for `file` (a warm reopen), drawn on the first render; the document is still opened, and read only where its version is not this one's. */
  initial?: (() => { document: CadDocument; value: T } | null) | null;
}

/** A document's load on screen (`useDocument`): one shape for every renderer. */
export interface DocumentLoad<T> {
  /** The document whose value is on screen, or read first. */
  document: CadDocument | null;
  /** What the reader made of it, on screen; kept while a newer version is read. */
  value: T | null;
  /** The version `value` is of ('' before one). */
  version: string;
  /** A read is under way: the first, or a new version's. */
  busy: boolean;
  /** A new version is read behind the value on screen. */
  updating: boolean;
  /** Before the first value: the read's phase, a backend's frame, and past a long read how long, `nearMemory` and `stop()`. */
  progress: Record<string, unknown> | null;
  /** What failed: the open or the first read (nothing on screen), or a later version (`version`: the value on screen kept). */
  failure: { error: any; version: string; retryable: boolean; stopped: boolean } | null;
  /** The value on screen broke after it was drawn (its reader's core lost it), else null. */
  faulted: unknown;
  /** The document is no longer there: the host is asked to reload. */
  gone: boolean;
  /** Its build, where its backend builds it. */
  build: CadDocumentBuild | null;
  /** The preview drawn now (its document's id), else null. */
  previewing: string | null;
  /** A preview that could not be read, else null. */
  previewFailure: unknown;
  /** What is drawn: the preview's value, else the document's. */
  drawn: T | null;
  /** The version of what is drawn. */
  drawnVersion: string;
  /** Open and read it afresh, the value on screen kept meanwhile. */
  retry(): void;
}
