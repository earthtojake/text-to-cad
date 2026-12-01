import type { CadDocument, CadDocumentBuild } from '@cad/core/client';

/**
 * What a reader is given beside the document (`DocumentReader`): what was read before and is still held -- the value
 * on screen, and, for a preview, the preview drawn before it -- whose work it may reuse but never releases; the
 * signal that ends the read (Stop, a newer version, the view closed); its progress, which the load shows before the
 * first value; whether the document runs near this device's memory; and whether it is a preview drawn over its
 * document (read with the document's word on what it holds, not its own).
 */
export interface DocumentReadContext<T> {
  previous: readonly T[];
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
