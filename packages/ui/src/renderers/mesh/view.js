import { meshViewFeatures } from '@cad/core/common/viewSettings.js';

/**
 * The page's half of the mesh files: an STL's and a 3MF's triangles (in a 3MF, its objects' colours), a GLB's native
 * glTF scene.
 * @type {import('../../file-viewer/types.js').DocumentTypeFacts}
 */
export const meshView = Object.freeze({
  id: 'mesh',
  types: ['stl', 'threemf', 'glb'],
  priority: 100,
  // No CAD edges: Solid, Parts where it has several, Clip, and Explode where its scene's parts move apart.
  features: meshViewFeatures,
  icon: 'stl-mesh',
  icons: Object.freeze({ threemf: '3mf-mesh', glb: 'glb-mesh' }),
});
