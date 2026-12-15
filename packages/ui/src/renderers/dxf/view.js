import { flatViewFeatures } from '@cad/core/common/viewSettings.js';

/**
 * The page's half of the 2D drawing format. A DXF is never artifact-managed: the page draws the file as it is.
 * @type {import('../../file-viewer/types.js').DocumentTypeFacts}
 */
export const dxfView = Object.freeze({
  id: 'dxf',
  types: ['dxf'],
  priority: 100,
  features: flatViewFeatures,
  icon: 'dxf',
});
