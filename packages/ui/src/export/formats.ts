import { isDocumentId } from '@cad/core/lib/cadRefs.js';
import type { ExportFormat } from '@cad/core/client';
import type { ExportView } from './context.js';

/**
 * One item of the Export menu: what the server writes, its name there, the file's extension, and
 * whether the file carries the animations the document's code made (an engine document's GLB).
 */
export interface ExportChoice {
  /** `label`: a format's own name, as it is written everywhere (STEP, Gerbers); `labelKey`: a word the
   * page's language says (Drill), which the menu says in it. */
  format: ExportFormat; label: string; labelKey?: string; extension: string; animations?: true;
  /** The usage count's name where it is not `export_<format>` (a control's name is letters and underscores). */
  control?: string;
}

const STEP: ExportChoice = { format: 'step', label: 'STEP', extension: '.step' };
const STL: ExportChoice = { format: 'stl', label: 'STL', extension: '.stl' };
const THREEMF: ExportChoice = { format: 'threemf', label: '3MF', extension: '.3mf' };
const GLB: ExportChoice = { format: 'glb', label: 'GLB', extension: '.glb' };
const ANIMATED_GLB: ExportChoice = { ...GLB, animations: true };
const XBF: ExportChoice = { format: 'xbf', label: 'XBF', extension: '.xbf' };
// An xbf's XBF is the file itself, as it is on disk: an xbf is not written from another.
const ORIGINAL: ExportChoice = { format: 'original', label: 'XBF', extension: '.xbf' };
/**
 * What the file on screen saves as, from its kind alone, so the menu has nothing to wait for: a kernel document (a STEP,
 * a model held by its id, a model's .xbf) as STEP, STL, 3MF, GLB and XBF (a model's .xbf, however it is named: the file
 * itself), each written in the page by the view core; the document's own exports list which it makes (`formats`). A
 * mesh file (an STL, a 3MF, a GLB) as the other two mesh kinds, each converted from it in the page by the view core
 * (`@cad/core`'s `meshConversion`). Any other file has none here: `cad export` writes a drawing's DXF and a KiCad
 * file's own exports.
 */
export function exportChoices({ file }: Pick<ExportView, 'file' | 'planar'>): ExportChoice[] {
  if (/\.(?:step|stp)$/i.test(file)) return [STEP, STL, THREEMF, ANIMATED_GLB, XBF];
  if (/\.stl$/i.test(file)) return [THREEMF, GLB];
  if (/\.3mf$/i.test(file)) return [STL, GLB];
  if (/\.glb$/i.test(file)) return [STL, THREEMF];
  // A model held by its id is its `.xbf`: its XBF is the file itself.
  if (isDocumentId(file) || /\.xbf$/i.test(file)) return [STEP, STL, THREEMF, ANIMATED_GLB, ORIGINAL];
  return [];
}
