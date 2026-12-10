import { DOCUMENT_TYPE_REGISTRY } from '@cad/core/lib/documentTypes.generated.js';
import type { ExportFormat } from '@cad/core/client';

/** One item of the Export menu: what the page asks its exports for (`format`), the format the file is written as
 * (`written`, a document type's id), that format's own name (as it is written everywhere), and the file's extension. */
export interface ExportChoice { format: ExportFormat; written: string; label: string; extension: string }

// A format is the id of the document type it is written as (`cad.registry`): its name and its file's extension are
// that type's.
const WRITTEN = new Map(DOCUMENT_TYPE_REGISTRY.documentTypes.map(type => [type.id, type]));

/**
 * What the document on screen saves as: each format its own exports make (`formats`, as its read says them, in that
 * order), named as its type is. The one that is the document's own file (`own`: an `.xbf`'s XBF, a STEP's STEP) is
 * offered as the file itself (`original`): it is not written from another. Each is written by the document's backend
 * (an engine's: `@cad/core`'s `createBackendExports`). A document whose exports name none has none here: `cad export`
 * writes a drawing's DXF and a KiCad file's own exports.
 */
export function exportChoices({ formats = [], own = '' }: { formats?: readonly string[]; own?: string }): ExportChoice[] {
  const original = own && formats.includes('original') ? own : '';
  return formats.flatMap((format) => {
    const type = WRITTEN.get(format);
    return type ? [{ format: (format === original ? 'original' : format) as ExportFormat, written: format, label: type.title,
      extension: type.extensions[0] }] : [];
  });
}
