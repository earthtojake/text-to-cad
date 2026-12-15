import { meshViewFeatures } from '@cad/core/common/viewSettings.js';
import { documentTypeId } from '@cad/core/lib/fileFormats.js';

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

// What a file of each type is made of, known before it is read, which its tools follow: a GLB's `nodes`, its native
// scene's, picked and named as nodes; a 3MF's `objects`; an STL's `bodies`, split of its triangles once it is on
// screen. `unit`: whether its coordinates have one, and so whether there is anything to measure in (an STL has none).
const MADE_OF = Object.freeze({
  stl: Object.freeze({ of: 'bodies', unit: false }),
  threemf: Object.freeze({ of: 'objects', unit: true }),
  glb: Object.freeze({ of: 'nodes', unit: true }),
});
const OBJECTS = Object.freeze({ of: 'objects', unit: true });

/** What a mesh file of the type `kind` names (a kind, an id, an extension) is made of; objects with a unit for no type. */
export function meshMadeOf(kind) {
  return MADE_OF[documentTypeId(kind)] || OBJECTS;
}
