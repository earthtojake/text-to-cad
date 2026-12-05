import { createContext, useContext, useEffect } from 'react';
import type { CadDocumentExports } from '@cad/core/client';
/**
 * The document on screen, by its name and revision, and the file it shows (whose kind says what it saves as).
 * `exports`: the document's own (`CadDocument.exports`: the formats the page writes it as, and what writes them), where
 * the renderer reads a `CadDocument`; a document with none has no Export.
 */
export interface ExportView {
  doc: string; revision: string; file: string; name: string; exports?: CadDocumentExports;
}
export const ExportContext = createContext<((source: ExportView | null) => void) | null>(null);
/** A renderer publishes only document state; its host owns saving files. */
export function useExportView(source: ExportView | null) {
  const publish = useContext(ExportContext);
  useEffect(() => { publish?.(source); return () => publish?.(null); }, [publish, source]);
}
