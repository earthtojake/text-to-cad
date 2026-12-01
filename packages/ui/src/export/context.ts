import { createContext, useContext, useEffect } from 'react';
import type { CadDocumentExports } from '@cad/core/client';
/**
 * The document on screen, by its server's name and revision, and the file it shows (whose kind
 * says what it saves as). `planar`: an engine document the view holds drawn flat on z=0, which
 * holds no solid, so it writes a DXF too; a renderer that cannot tell leaves it out. `exports`: the
 * document's own (`CadDocument.exports`: the formats it offers and the jobs that make them, at its
 * version), where the renderer reads a `CadDocument`; else the host's service makes them.
 */
export interface ExportView {
  doc: string; revision: string; file: string; name: string; planar?: boolean; exports?: CadDocumentExports;
}
export const ExportContext = createContext<((source: ExportView | null) => void) | null>(null);
/** A renderer publishes only document state; its host owns saving files. */
export function useExportView(source: ExportView | null) {
  const publish = useContext(ExportContext);
  useEffect(() => { publish?.(source); return () => publish?.(null); }, [publish, source]);
}
