import { meshViewFeatures } from '@cad/core/common/viewSettings.js';

/**
 * The page's half of the robot descriptions: links joined by joints. An SRDF is shown on the URDF it is about.
 * @type {import('../../file-viewer/types.js').DocumentTypeFacts}
 */
export const robotView = Object.freeze({
  id: 'robot',
  types: ['urdf', 'srdf'],
  priority: 100,
  // Solid and Clip, and Parts where it has several link meshes.
  features: meshViewFeatures,
  icon: 'robot',
});
