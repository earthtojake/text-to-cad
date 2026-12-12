import { fieldViewFeatures } from '@cad/core/common/viewSettings.js';

/**
 * The page's half of an implicit model: a field, which the engine answers as what to march it with.
 * @type {import('../../file-viewer/types.js').DocumentTypeFacts}
 */
export const fieldView = Object.freeze({
  id: 'field',
  types: ['gsl'],
  priority: 100,
  // A field is always shaded; its march supports Clip.
  features: fieldViewFeatures,
  icon: 'field',
});
