import { flatViewFeatures } from '@cad/core/common/viewSettings.js';

/**
 * The page's half of a KiCad schematic. Never artifact-managed: the page draws the files as they are.
 * @type {import('../../file-viewer/types.js').DocumentTypeFacts}
 */
export const schematicView = Object.freeze({
  id: 'schematic',
  types: ['kicad_sch'],
  priority: 100,
  features: flatViewFeatures,
  // A KiCad file's icon, the board's.
  icon: 'kicad_pcb',
  // The page's own reader plots it, so the page draws its picture for the home.
  picture: 'page',
});
