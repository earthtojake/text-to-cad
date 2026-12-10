import { DOCUMENT_TYPE_REGISTRY } from '@cad/core/lib/documentTypes.generated.js';
import type { ExportFormat } from '@cad/core/client';

/** One item of the Export menu: what the page asks its exports for (`format`), the format the file is written as
 * (`written`, a document type's id), that format's own name (as it is written everywhere), the file's extension, and
 * the name its use is counted by (`control`, one of the usage's `CONTROLS`). */
export interface ExportChoice { format: ExportFormat; written: string; label: string; extension: string; control: string }

// A format is the id of the document type it is written as (`cad.registry`): its name and its file's extension are
// that type's.
const WRITTEN = new Map(DOCUMENT_TYPE_REGISTRY.documentTypes.map(type => [type.id, type]));

/**
 * What the document on screen saves as: each format its own exports make (`formats`, as its read says them, in that
 * order), named as its type is. The one that is the document's own file (`own`: an `.xbf`'s XBF, a STEP's STEP) is
 * offered as the file itself (`original`): it is not written from another. Each is written by the document's backend
 * (an engine's: `@cad/core`'s `createBackendExports`). A document whose exports name none has none here: `cad export`
 * writes a drawing's DXF and a KiCad file's own exports.
 *
 * An item's use is counted by the name the released viewer counted it by, so a count reads against an earlier
 * release's: the format its file is written as (`export_step`, `export_threemf`: the type's id), the document's own
 * file too (a STEP's STEP is `export_step`, as an `.xbf`'s STEP is), but for a model's own document (its type's
 * `held`: an `.xbf`) taken as the file it is, which is `export_original`, apart from the XBF written of a STEP
 * (`export_xbf`).
 */
export function exportChoices({ formats = [], own = '' }: { formats?: readonly string[]; own?: string }): ExportChoice[] {
  const original = own && formats.includes('original') ? own : '';
  return formats.flatMap((format) => {
    const type = WRITTEN.get(format);
    if (!type) return [];
    const itself = format === original;
    return [{ format: (itself ? 'original' : format) as ExportFormat, written: format, label: type.title,
      extension: type.extensions[0], control: itself && type.held ? 'export_original' : `export_${format}` }];
  });
}
