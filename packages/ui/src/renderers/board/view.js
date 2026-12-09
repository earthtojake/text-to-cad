import { flatViewFeatures } from '@cad/core/common/viewSettings.js';

/**
 * The page's half of a KiCad board. Never artifact-managed: the page draws the file as it is.
 * @type {import('../../file-viewer/types.js').DocumentTypeFacts}
 */
export const boardView = Object.freeze({
  id: 'board',
  types: ['kicad_pcb'],
  priority: 100,
  features: flatViewFeatures,
  icon: 'kicad_pcb',
  // The page's own reader plots it, so the page draws its picture for the home.
  picture: 'page',
});
