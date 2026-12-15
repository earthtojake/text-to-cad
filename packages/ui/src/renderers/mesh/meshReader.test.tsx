import { cleanup, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { useDocument } from '../../../dist/renderers/workspace/useDocument.js';
import { heldMesh, meshReader, rememberMesh, releaseMesh, MESH_OPENING } from '../../../dist/renderers/mesh/meshReader.js';

// The mesh family's reader under the document hook, over a stand-in backend of one mesh document: what its value says
// of each format, and a file opened again drawn at once of the decode the page still holds.

/** A binary STL of one triangle. */
function stl() {
  const bytes = new Uint8Array(84 + 50);
  const view = new DataView(bytes.buffer);
  view.setUint32(80, 1, true);
  [0, 0, 0, 10, 0, 0, 0, 10, 0].forEach((value, index) => view.setFloat32(84 + 12 + index * 4, value, true));
  return bytes;
}

let documentIds = 0;
function backend(name: string, bytes: Uint8Array) {
  const reads: string[] = [];
  const id = `mesh-${++documentIds}`;
  const document = { id, kind: name.split('.').pop(), name, version: 'v1', files: [{ name, size: bytes.byteLength, version: 'v1' }],
    async read(file: string) { reads.push(file); return bytes; } };
  return { documents: { open: async () => document }, reads };
}

afterEach(() => { cleanup(); });

it('an STL is read into one scene of its triangles, in no unit, its decode kept for its bodies; opened again, it is drawn at once and not read', async () => {
  const { documents, reads } = backend('part.stl', stl());
  const file = '/models/part.stl';
  const open = () => renderHook(() => useDocument({ documents, file, read: meshReader({ name: 'part.stl' }), release: releaseMesh, opening: MESH_OPENING,
    adopt: (_value: unknown, document: unknown) => { rememberMesh(documents, file, document); }, initial: () => heldMesh(documents, file, 'part.stl') }));
  const first = open();
  expect(first.result.current).toMatchObject({ value: null, busy: true, progress: { label: 'Reading model' } });
  await waitFor(() => expect(first.result.current.value).not.toBeNull());
  const value = first.result.current.value as any;
  expect([value.kind, value.empty, value.sliced, value.annotationUnits, Boolean(value.scene), value.meshData.vertices.length]).toEqual(['stl', false, false, '', true, 9]);
  expect(reads).toEqual(['part.stl']);
  first.unmount();
  const again = open();
  // Its own scene, of the same decode, on the first render.
  const warm = again.result.current.value as any;
  expect([warm?.kind, warm?.meshData, warm?.scene === value.scene]).toEqual(['stl', value.meshData, false]);
  await waitFor(() => expect(again.result.current.busy).toBe(false));
  expect(reads).toEqual(['part.stl']);
  expect(heldMesh({ open: async () => null }, file)).toBeNull();
});

it('a file that holds no triangles is a value with no scene, said empty', async () => {
  const empty = new Uint8Array(84);
  const { documents } = backend('empty.stl', empty);
  const hook = renderHook(() => useDocument({ documents, file: '/models/empty.stl', read: meshReader({ name: 'empty.stl' }), release: releaseMesh }));
  await waitFor(() => expect(hook.result.current.value).not.toBeNull());
  expect(hook.result.current.value).toMatchObject({ kind: 'stl', scene: null, empty: true, sliced: false });
});
