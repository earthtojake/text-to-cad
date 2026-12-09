import { documentViewFeatures } from '@cad/core/common/viewSettings.js';

/**
 * The page's half of the types the engine reads and serves as a document: an `.xbf` (a model's), and a STEP, which
 * opens as one.
 * @type {import('../../file-viewer/types.js').DocumentTypeFacts}
 */
export const xbfView = Object.freeze({
  id: 'xbf',
  types: ['xbf', 'step'],
  // An .xbf and a STEP are this one's, above any renderer that takes whatever the viewer calls CAD.
  priority: 110,
  // Everything when it has several parts; no Parts or Explode when it has one.
  features: documentViewFeatures,
  // One icon for the format: part or assembly is structure, which the tree shows.
  icon: 'step',
});
